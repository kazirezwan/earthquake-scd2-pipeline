"""USGS GeoJSON summary feeds with retries."""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

FEEDS = {
    "day": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson",
    "week": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_week.geojson",
    "month": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_month.geojson",
}
USER_AGENT = "earthquake-scd2-pipeline/1.0 (+https://github.com/kazirezwan/earthquake-scd2-pipeline)"


def get_json(url: str, attempts: int = 5, base_delay: float = 2.0, session=None) -> dict:
    session = session or requests.Session()
    last = None
    for i in range(attempts):
        try:
            r = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            last = e
            if i < attempts - 1:
                time.sleep(base_delay * 2**i)
    raise RuntimeError(f"giving up on {url}: {last}")


def fetch(window: str) -> dict:
    return get_json(FEEDS[window])


def load_fixture(path: Path) -> dict:
    return json.loads(path.read_text())
