from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

SITE_SRC = Path(__file__).resolve().parents[1] / "site"
TABLES = ["revisions", "changes", "daily", "largest", "recent", "latest_changes"]


def publish(marts: dict, out: Path, run_stats: dict) -> None:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE_SRC, out)
    (out / "data").mkdir(exist_ok=True)
    for name in TABLES:
        (out / "data" / f"{name}.json").write_text(marts[name].to_json(orient="records", date_format="iso"))
    meta = {
        "dataset": "usgs_earthquake_events_scd2",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "USGS Earthquake Hazards Program GeoJSON summary feeds (public domain)",
        "grain": "one row per event version (SCD Type 2: valid_from / valid_to / is_current)",
        "overall": marts["overall"],
        "row_counts": {n: len(marts[n]) for n in TABLES},
        "schema": marts["schema"],
        "last_run": run_stats,
    }
    (out / "data" / "meta.json").write_text(json.dumps(meta, indent=1, default=str))
