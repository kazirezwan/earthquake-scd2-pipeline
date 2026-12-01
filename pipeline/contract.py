"""Contract for the USGS summary GeoJSON feed."""
from __future__ import annotations

STATUSES = {"automatic", "reviewed", "deleted"}


class ContractError(ValueError):
    pass


def validate(feed: dict) -> list[dict]:
    """Return feature list if the feed is valid, else raise with every problem found."""
    errors = []
    if feed.get("type") != "FeatureCollection":
        errors.append("not a FeatureCollection")
    meta = feed.get("metadata", {})
    if meta.get("status") not in (200, None):
        errors.append(f"metadata.status={meta.get('status')}")
    feats = feed.get("features")
    if not isinstance(feats, list):
        raise ContractError("features is not a list")
    if meta.get("count") is not None and meta["count"] != len(feats):
        errors.append(f"metadata.count={meta['count']} but {len(feats)} features")
    for f in feats:
        p, g, fid = f.get("properties", {}), f.get("geometry") or {}, f.get("id")
        where = f"feature {fid!r}"
        if not fid:
            errors.append("feature without id")
            continue
        for k in ("time", "updated"):
            if not isinstance(p.get(k), int):
                errors.append(f"{where}: {k} is not an integer epoch-ms")
        if isinstance(p.get("time"), int) and isinstance(p.get("updated"), int) and p["updated"] < p["time"]:
            errors.append(f"{where}: updated before origin time")
        if p.get("mag") is not None and not -2 <= p["mag"] <= 10:
            errors.append(f"{where}: magnitude {p['mag']} out of range")
        if p.get("status") not in STATUSES:
            errors.append(f"{where}: unknown status {p.get('status')!r}")
        c = g.get("coordinates")
        if not (isinstance(c, list) and len(c) == 3):
            errors.append(f"{where}: coordinates must be [lon, lat, depth]")
        elif not (-180 <= c[0] <= 180 and -90 <= c[1] <= 90):
            errors.append(f"{where}: coordinates out of range {c}")
        if len(errors) > 25:
            break
    if errors:
        raise ContractError("; ".join(errors[:25]))
    return feats
