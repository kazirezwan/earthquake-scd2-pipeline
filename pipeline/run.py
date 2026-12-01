"""python -m pipeline.run --store store --site _site [--fixture FILE ...]"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from pipeline.contract import validate
from pipeline.extract import fetch, load_fixture
from pipeline.marts import build_marts
from pipeline.publish import publish
from pipeline.scd2 import HISTORY, merge, snapshot_frame


def run(store: Path, site: Path, fixtures: list[Path] | None = None, now: datetime | None = None) -> dict:
    now = (now or datetime.now(UTC)).replace(tzinfo=None)
    first = not (store / HISTORY).exists()
    feeds = [load_fixture(f) for f in fixtures] if fixtures else [fetch("month" if first else "day")]
    stats = {"window": "fixtures" if fixtures else ("month" if first else "day"), "runs": []}
    for feed in feeds:
        features = validate(feed)
        stats["runs"].append({"features": len(features), **merge(store, snapshot_frame(features), now)})
    marts = build_marts(store)
    publish(marts, site, {**stats, "run_at": now.isoformat(timespec="seconds")})
    return {**stats, "overall": marts["overall"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default="store")
    ap.add_argument("--site", default="_site")
    ap.add_argument("--fixture", action="append", default=None)
    a = ap.parse_args()
    print(json.dumps(run(Path(a.store), Path(a.site), [Path(f) for f in a.fixture] if a.fixture else None), indent=1, default=str))
