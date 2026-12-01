"""Slowly Changing Dimension Type 2 history of earthquake events.

USGS keeps revising events after first publication (automatic -> reviewed, magnitude and location
updates, deletions). Each distinct version of an event becomes a row with a validity interval:

    valid_from = the source `updated` time of that version
    valid_to   = valid_from of the next version (NULL while current)

Snapshots older than the current version (out-of-order delivery) are ignored; identical re-deliveries
are no-ops, so the merge is idempotent.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

TRACKED = ["mag", "mag_type", "place", "lat", "lon", "depth_km", "status", "event_type", "sig", "tsunami"]
HISTORY = "events_history.parquet"


def snapshot_frame(features: list[dict]) -> pd.DataFrame:
    rows = []
    for f in features:
        p, (lon, lat, depth) = f["properties"], f["geometry"]["coordinates"]
        rows.append({
            "event_id": f["id"], "mag": p.get("mag"), "mag_type": p.get("magType"), "place": p.get("place"),
            "lat": round(lat, 4), "lon": round(lon, 4), "depth_km": None if depth is None else round(depth, 2),
            "status": p.get("status"), "event_type": p.get("type"), "sig": p.get("sig"), "tsunami": p.get("tsunami"),
            "net": p.get("net"), "event_time": pd.Timestamp(p["time"], unit="ms"), "updated_at": pd.Timestamp(p["updated"], unit="ms"),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values("updated_at").drop_duplicates("event_id", keep="last").reset_index(drop=True)


def _hash_expr(alias: str) -> str:
    cols = ", ".join(f"coalesce(cast({alias}.{c} as varchar), '∅')" for c in TRACKED)
    return f"md5(concat_ws('|', {cols}))"


CHANGE_KIND = """
    case when s.status = 'deleted' and c.status <> 'deleted' then 'deleted'
         when s.status = 'reviewed' and c.status = 'automatic' and s.mag is not distinct from c.mag then 'reviewed'
         when s.mag is distinct from c.mag then 'magnitude_revised'
         when s.lat is distinct from c.lat or s.lon is distinct from c.lon or s.depth_km is distinct from c.depth_km then 'location_revised'
         else 'other_attribute' end"""


def merge(store: Path, snapshot: pd.DataFrame, loaded_at: datetime) -> dict:
    path = store / HISTORY
    con = duckdb.connect()
    con.register("snap", snapshot)
    con.execute(f"create table s as select *, {_hash_expr('snap')} as row_hash from snap")
    if path.exists():
        con.execute(f"create table h as select * from read_parquet('{path}')")
    else:
        con.execute("""create table h as select *, updated_at as valid_from, cast(null as timestamp) as valid_to,
                       true as is_current, 1 as version, 'insert' as change_kind, cast(null as timestamp) as loaded_at
                       from s where false""")
    stats = {}
    stats["new_events"] = con.execute("select count(*) from s anti join h on h.event_id = s.event_id").fetchall()[0][0]
    con.execute("""create table changed as
        select s.*, c.version as prev_version, c.status as prev_status, c.mag as prev_mag, c.lat as prev_lat, c.lon as prev_lon,
               c.depth_km as prev_depth
        from s join h c on c.event_id = s.event_id and c.is_current
        where s.row_hash <> c.row_hash and s.updated_at > c.valid_from""")
    stats["new_versions"] = con.execute("select count(*) from changed").fetchall()[0][0]
    stats["stale_snapshots_ignored"] = con.execute("""select count(*) from s join h c on c.event_id = s.event_id and c.is_current
        where s.row_hash <> c.row_hash and s.updated_at <= c.valid_from""").fetchall()[0][0]
    # 1. close the current version of every changed event
    con.execute("update h set valid_to = c.updated_at, is_current = false from changed c where h.event_id = c.event_id and h.is_current")
    # 2. append new versions and brand-new events
    cols = ", ".join(snapshot.columns)
    kind = CHANGE_KIND.replace("c.status", "s.prev_status").replace("c.mag", "s.prev_mag").replace("c.lat", "s.prev_lat") \
        .replace("c.lon", "s.prev_lon").replace("c.depth_km", "s.prev_depth")
    con.execute(f"""insert into h by name
        select {cols}, row_hash, updated_at as valid_from, null as valid_to, true as is_current,
               prev_version + 1 as version, {kind} as change_kind, ?::timestamp as loaded_at
        from changed s""", [loaded_at])
    con.execute(f"""insert into h by name
        select {cols}, row_hash, updated_at as valid_from, null as valid_to, true as is_current, 1 as version,
               'insert' as change_kind, ?::timestamp as loaded_at
        from s where not exists (select 1 from h where h.event_id = s.event_id)""", [loaded_at])
    stats["history_rows"] = con.execute("select count(*) from h").fetchall()[0][0]
    stats["events"] = con.execute("select count(distinct event_id) from h").fetchall()[0][0]
    bad = con.execute("select count(*) from (select event_id from h where is_current group by 1 having count(*) <> 1)").fetchall()[0][0]
    if bad:
        raise AssertionError(f"SCD2 invariant broken: {bad} events without exactly one current row")
    if stats["new_events"] or stats["new_versions"] or not path.exists():
        store.mkdir(parents=True, exist_ok=True)
        tmp = store / (HISTORY + ".tmp")
        con.execute(f"copy (select * from h order by event_id, version) to '{tmp}' (format parquet, compression zstd)")
        tmp.replace(path)
    return stats


def as_of(store: Path, ts: str) -> pd.DataFrame:
    """Point-in-time view: what the catalogue said at `ts` (by source update time)."""
    return duckdb.sql(f"""select * from read_parquet('{store / HISTORY}')
        where valid_from <= timestamp '{ts}' and (valid_to is null or valid_to > timestamp '{ts}')""").df()
