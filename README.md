# Earthquake catalogue with SCD Type 2 history

[![Pipeline + Pages](https://github.com/kazirezwan/earthquake-scd2-pipeline/actions/workflows/pipeline.yml/badge.svg)](https://github.com/kazirezwan/earthquake-scd2-pipeline/actions/workflows/pipeline.yml)

**Live dashboard:** https://kazirezwan.github.io/earthquake-scd2-pipeline/ · refreshed every 3 hours

USGS publishes an earthquake within minutes as an *automatic* solution, then keeps revising it: a
seismologist reviews it, the magnitude changes, the epicentre moves, sometimes the event is deleted.
A naive pipeline overwrites those rows and loses the story. This one stores **every version** as a
Slowly Changing Dimension Type 2, so you can ask "what did the catalogue say at time *t*?" and measure
how much, and how fast, each seismic network revises its events.

## Pipeline

1. **Extract** the USGS GeoJSON summary feed (the month window on the first run, then the day window every
   3 hours), with retries and exponential backoff.
2. **Contract**: FeatureCollection shape, count consistency, epoch-ms times, `updated ≥ time`, magnitude and
   coordinate ranges, known status values. All problems are reported together and the run fails closed.
3. **Snapshot**: flatten and deduplicate by event id (latest `updated` wins).
4. **SCD2 merge** in DuckDB (`pipeline/scd2.py`):
   - new event → version 1
   - tracked attributes changed (hash of 10 columns) **and** source `updated` is newer → close the current row
     (`valid_to`, `is_current = false`) and append version *n+1*, classified as `reviewed`, `magnitude_revised`,
     `location_revised`, `deleted` or `other_attribute`
   - same hash → no-op; older `updated` with different values → counted as a stale snapshot and ignored
   - invariant check: exactly one current row per event, otherwise the run aborts before writing
5. **Persist** `events_history.parquet` to the `data` branch (rewritten atomically, and only when something changed).
6. **Marts + publish**: revision behaviour by network (share revised, mean |Δmag|, median hours to review), change
   kinds, daily counts by magnitude band, largest events, latest revisions, and a 7-day M2.5+ map. Also
   `meta.json` with schema, row counts and run stats.

## Point-in-time queries

```python
from pipeline.scd2 import as_of
as_of(Path("store"), "2026-12-01 12:00:00")   # the catalogue as it stood at noon on 1 Dec
```

```sql
select * from read_parquet('events_history.parquet')
where valid_from <= timestamp '2026-12-01 12:00' and (valid_to is null or valid_to > timestamp '2026-12-01 12:00');
```

## Tests

`pytest` (7 tests) on fixture feeds that contain magnitude revisions, location revisions, a deletion,
brand-new events and three **stale out-of-order copies**:

- the contract reports multiple violations at once
- exactly one current row per event
- validity intervals are contiguous and versions are 1..n
- change kinds are classified
- re-delivering the same feed is a no-op, and stale copies never land
- `as_of` returns version 1 just before a revision and version 2 after it
- end-to-end publish

## Run it

```bash
pip install -r requirements.txt && pytest -q
python -m pipeline.run --store /tmp/s --site /tmp/site --fixture tests/fixtures/month.json --fixture tests/fixtures/day.json
python -m pipeline.run --store store --site _site      # live feed
```

Data: USGS Earthquake Hazards Program (public domain). Map tiles © OpenStreetMap contributors. MIT licence.
