import copy
import json
from datetime import datetime
from pathlib import Path

import duckdb
import pytest

from pipeline.contract import ContractError, validate
from pipeline.run import run
from pipeline.scd2 import HISTORY, as_of, merge, snapshot_frame

FIX = Path(__file__).parent / "fixtures"
T0, T1 = datetime(2026, 11, 30, 0, 0), datetime(2026, 12, 1, 0, 0)


def feed(name):
    return json.loads((FIX / f"{name}.json").read_text())


def hist(store):
    return duckdb.sql(f"select * from read_parquet('{store / HISTORY}') order by event_id, version").df()


@pytest.fixture
def loaded(tmp_path):
    merge(tmp_path, snapshot_frame(validate(feed("month"))), T0)
    merge(tmp_path, snapshot_frame(validate(feed("day"))), T1)
    return tmp_path


def test_contract_accepts_fixtures_and_rejects_bad_features():
    assert len(validate(feed("month"))) == 240
    bad = copy.deepcopy(feed("day"))
    bad["features"][0]["properties"]["status"] = "maybe"
    bad["features"][1]["geometry"]["coordinates"] = [500, 0, 1]
    bad["features"][2]["properties"]["updated"] = 1
    with pytest.raises(ContractError) as e:
        validate(bad)
    assert "unknown status" in str(e.value) and "out of range" in str(e.value) and "updated before" in str(e.value)


def test_exactly_one_current_row_per_event(loaded):
    h = hist(loaded)
    assert (h.groupby("event_id")["is_current"].sum() == 1).all()
    assert h["event_id"].nunique() == 245


def test_validity_intervals_are_contiguous(loaded):
    h = hist(loaded)
    for _, g in h.groupby("event_id"):
        g = g.sort_values("version")
        assert list(g["version"]) == list(range(1, len(g) + 1))
        for a, b in zip(g.itertuples(), g.iloc[1:].itertuples(), strict=False):
            assert a.valid_to == b.valid_from  # closed exactly when the next version starts
        assert g.iloc[-1]["valid_to"] is None or str(g.iloc[-1]["valid_to"]) in ("NaT", "None")


def test_change_kinds_are_classified(loaded):
    kinds = hist(loaded).query("version > 1")["change_kind"].value_counts().to_dict()
    assert set(kinds) <= {"magnitude_revised", "location_revised", "deleted", "reviewed", "other_attribute"}
    assert kinds.get("magnitude_revised", 0) >= 1 and kinds.get("location_revised", 0) >= 1 and kinds.get("deleted", 0) >= 1


def test_stale_snapshot_is_ignored_and_merge_is_idempotent(loaded):
    before = hist(loaded)
    stats = merge(loaded, snapshot_frame(validate(feed("day"))), datetime(2026, 12, 2))
    assert stats["new_events"] == 0 and stats["new_versions"] == 0 and stats["stale_snapshots_ignored"] == 3
    after = hist(loaded)
    assert len(before) == len(after)
    assert not (after["mag"] == 9.9).any()  # the out-of-order copy never landed


def test_point_in_time_query(loaded):
    h = hist(loaded)
    revised = h[h["version"] == 2].iloc[0]
    v1 = h[(h["event_id"] == revised["event_id"]) & (h["version"] == 1)].iloc[0]
    just_before = (revised["valid_from"] - __import__("pandas").Timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S")
    then = as_of(loaded, just_before).set_index("event_id").loc[revised["event_id"]]
    assert then["mag"] == v1["mag"] and then["version"] == 1
    now = as_of(loaded, "2030-01-01 00:00:00").set_index("event_id").loc[revised["event_id"]]
    assert now["version"] == 2


def test_end_to_end_publish(tmp_path):
    out = run(tmp_path / "store", tmp_path / "site", fixtures=[FIX / "month.json", FIX / "day.json"], now=T1)
    assert out["overall"]["events"] == 245
    meta = json.loads((tmp_path / "site" / "data" / "meta.json").read_text())
    assert meta["grain"].startswith("one row per event version")
    rev = json.loads((tmp_path / "site" / "data" / "revisions.json").read_text())
    assert rev and all(0 <= r["pct_revised"] <= 100 for r in rev)
    assert (tmp_path / "site" / "index.html").exists()
