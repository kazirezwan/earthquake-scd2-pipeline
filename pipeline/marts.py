"""Marts over the SCD2 history."""
from __future__ import annotations

from pathlib import Path

import duckdb

from pipeline.scd2 import HISTORY


def build_marts(store: Path) -> dict:
    con = duckdb.connect()
    con.execute(f"create view h as select * from read_parquet('{store / HISTORY}')")
    con.execute("create view cur as select * from h where is_current and status <> 'deleted'")
    con.execute("create view ref as select max(event_time) as t from cur")
    q = lambda sql: con.execute(sql).df()  # noqa: E731

    revisions = q("""
        with per_event as (
            select event_id, any_value(net) as net, max(version) as versions,
                   arg_min(mag, version) as first_mag, arg_max(mag, version) as last_mag,
                   min(valid_from) filter (where status = 'reviewed') - min(valid_from) as time_to_review,
                   bool_or(status = 'automatic') as was_automatic
            from h group by event_id)
        select net, count(*) as events,
               round(100.0 * avg((versions > 1)::int), 1) as pct_revised,
               round(avg(versions), 2) as avg_versions,
               round(avg(abs(last_mag - first_mag)) filter (where versions > 1), 3) as mean_abs_mag_change,
               round(median(epoch(time_to_review) / 3600) filter (where was_automatic and time_to_review is not null), 1) as median_hours_to_review
        from per_event group by net having count(*) >= 5 order by events desc limit 15""")

    changes = q("select change_kind, count(*) as rows from h group by 1 order by 2 desc")

    daily = q("""
        select cast(event_time as date) as day,
               count(*) filter (where mag < 2.5) as m_lt_2_5,
               count(*) filter (where mag >= 2.5 and mag < 4.5) as m_2_5_4_5,
               count(*) filter (where mag >= 4.5) as m_ge_4_5
        from cur, ref where event_time >= ref.t - interval 30 day and event_type = 'earthquake'
        group by 1 order by 1""")

    largest = q("""
        select event_id, event_time, mag, mag_type, place, depth_km, status, version, net
        from cur, ref where event_time >= ref.t - interval 30 day order by mag desc nulls last limit 20""")

    recent = q("""
        select event_id, event_time, mag, place, lat, lon, depth_km, status, version
        from cur, ref where event_time >= ref.t - interval 7 day and mag >= 2.5 order by mag desc limit 1500""")

    latest_changes = q("""
        select event_id, version, change_kind, valid_from, mag, status, place
        from h where version > 1 order by valid_from desc limit 25""")

    overall = con.execute("""select count(*), count(distinct event_id), count(*) filter (where is_current),
                             min(event_time), max(event_time), max(loaded_at) from h""").fetchall()[0]
    schema = [{"name": r[0], "type": r[1]} for r in con.execute("describe h").fetchall()]
    return {"revisions": revisions, "changes": changes, "daily": daily, "largest": largest, "recent": recent,
            "latest_changes": latest_changes,
            "overall": {"history_rows": overall[0], "events": overall[1], "current_rows": overall[2],
                        "first_event": str(overall[3]), "last_event": str(overall[4]), "last_load": str(overall[5])},
            "schema": schema}
