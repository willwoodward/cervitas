"""Read-side queries shared by the live API and the static (GitHub Pages) export."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from typing import Any

from . import db, geo, representatives, topics
from .councils import BY_SLUG, COUNCILS
from .items import TYPES, serialise


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _days(n: int) -> str:
    return (datetime.now(UTC) + timedelta(days=n)).replace(microsecond=0).isoformat()


# What counts as "current" for each type (keeps lists and the static export lean)
RELEVANCE_SQL = {
    "consultation": "(closes_at IS NULL OR closes_at >= :past365)",
    "funding": "(closes_at IS NULL OR closes_at >= :past30)",
    "planning": "(published_at IS NULL OR published_at >= :past90)",
    "roadworks": "(ends_at IS NULL OR ends_at >= :past1)",
    "event": "(coalesce(ends_at, starts_at) >= :past1)",
    "council_meeting": "(starts_at >= :past120)",
    "policing": "(published_at >= :past60)",
}


def _params() -> dict[str, Any]:
    return {
        "now": _now_iso(),
        "past1": _days(-1),
        "past30": _days(-30),
        "past60": _days(-60),
        "past90": _days(-90),
        "past120": _days(-120),
        "past365": _days(-365),
    }


SORTS = {
    "closing": "CASE WHEN closes_at IS NULL OR closes_at < :now THEN 1 ELSE 0 END, closes_at ASC",
    "newest": "coalesce(published_at, first_seen_at) DESC",
    "soonest": "CASE WHEN coalesce(ends_at, starts_at) < :now THEN 1 ELSE 0 END, starts_at ASC",
    "recent": "starts_at DESC",
}
DEFAULT_SORT = {
    "consultation": "closing",
    "funding": "closing",
    "event": "soonest",
    "council_meeting": "soonest",
    "roadworks": "soonest",
    "planning": "newest",
    "policing": "newest",
}


def list_items(
    *,
    type: str | None = None,
    council: str | None = None,
    near: tuple[float, float] | None = None,
    radius_km: float | None = None,
    q: str | None = None,
    topic: str | None = None,
    status: str | None = None,
    sort: str | None = None,
    scope: str | None = None,
    source: str | None = None,
    limit: int = 50,
    offset: int = 0,
    include_hidden: bool = False,
    relevant_only: bool = True,
) -> dict[str, Any]:
    where, p = [], _params()
    if not include_hidden:
        where.append("hidden=0")
    if type:
        types = [t for t in type.split(",") if t in TYPES]
        where.append(f"type IN ({','.join(':t' + str(i) for i in range(len(types)))})")
        p.update({f"t{i}": t for i, t in enumerate(types)})
        if relevant_only:
            rel = [f"(type=:t{i} AND {RELEVANCE_SQL[t]})" for i, t in enumerate(types)]
            where.append("(" + " OR ".join(rel) + ")")
    if council:
        if council == "none":
            where.append("council_slug IS NULL")
        else:
            where.append("council_slug=:council")
            p["council"] = council
    if source:
        where.append("source_id=:source")
        p["source"] = source
    if topic:
        where.append("EXISTS (SELECT 1 FROM json_each(items.topics) WHERE value=:topic)")
        p["topic"] = topic
    if scope:
        where.append("coalesce(json_extract(extra,'$.scope'),'local')=:scope")
        p["scope"] = scope
    if q:
        terms = " ".join(f'"{w}"*' for w in q.replace('"', " ").split() if w)
        if terms:
            where.append("id IN (SELECT id FROM items_fts WHERE items_fts MATCH :q)")
            p["q"] = terms
    if near:
        lat, lng = near
        r = radius_km or 10
        dlat = r / 111.0
        dlng = r / (111.0 * max(math.cos(math.radians(lat)), 0.2))
        where.append("lat BETWEEN :lat0 AND :lat1 AND lng BETWEEN :lng0 AND :lng1")
        p.update(lat0=lat - dlat, lat1=lat + dlat, lng0=lng - dlng, lng1=lng + dlng)
    sql_where = " AND ".join(where) or "1=1"
    sort_key = sort or (DEFAULT_SORT.get(type.split(",")[0]) if type else "newest") or "newest"
    order = SORTS.get(sort_key, SORTS["newest"])
    rows = db.query(f"SELECT * FROM items WHERE {sql_where} ORDER BY {order}", p)
    items = [serialise(r) for r in rows]
    if status:
        wanted = set(status.split(","))
        if "closing_soon" in wanted:
            soon = _days(14)
            items = [i for i in items if i["status"] == "open" and i["closes_at"] and i["closes_at"] <= soon]
        else:
            items = [i for i in items if i["status"] in wanted]
    if near:
        lat, lng = near
        for i in items:
            loc = i["location"]
            i["distance_km"] = round(geo.haversine_km(lat, lng, loc["lat"], loc["lng"]), 2) if loc else None
        items = [i for i in items if i["distance_km"] is not None and i["distance_km"] <= (radius_km or 10)]
        if sort_key in (None, "distance") or not sort:
            # Exact addresses first; town-centre guesses after, as their distance means little.
            items.sort(key=lambda i: (bool(i["location"].get("approx")), i["distance_km"]))
    total = len(items)
    return {"items": items[offset : offset + limit], "total": total}


def get_item(item_id: str) -> dict | None:
    row = db.one("SELECT * FROM items WHERE id=?", (item_id,))
    if not row or row["hidden"] == 1:
        return None
    item = serialise(row, with_body=True)
    related_rows = db.query(
        "SELECT * FROM items WHERE type=? AND id!=? AND hidden=0 AND EXISTS (SELECT 1 FROM json_each(items.topics) t "
        "WHERE t.value IN (SELECT value FROM json_each(?))) ORDER BY coalesce(published_at, first_seen_at) DESC LIMIT 4",
        (row["type"], item_id, row["topics"] or "[]"),
    )
    item["related"] = [serialise(r) for r in related_rows]
    return item


def area(postcode: str) -> dict | None:
    pc = geo.lookup_postcode(postcode)
    if not pc or pc.get("lat") is None:
        return None
    lat, lng = pc["lat"], pc["lng"]
    council = geo.council_at(lat, lng)
    dea = geo.dea_at(lat, lng)
    assembly = geo.assembly_constituency_at(lat, lng)
    reps = representatives.for_area(pc.get("constituency"), assembly, council, dea)
    town = geo.nearest_place(lat, lng)
    return {
        "postcode": pc["postcode"],
        "lat": lat,
        "lng": lng,
        "council": {"slug": council, "name": BY_SLUG[council].short} if council else None,
        "dea": {"name": dea} if dea else None,
        "ward": pc.get("ward"),
        "constituency": pc.get("constituency"),
        "assembly_constituency": assembly,
        "place_name": town or pc.get("ward") or dea,
        "representatives": reps,
    }


def stats() -> dict:
    p = _params()
    counts = {}
    for t in TYPES:
        row = db.one(
            f"SELECT count(*) AS n FROM items WHERE hidden=0 AND type=:t AND {RELEVANCE_SQL[t]}", {**p, "t": t}
        )
        counts[t] = row["n"] if row else 0
    open_consult = db.one(
        "SELECT count(*) AS n FROM items WHERE hidden=0 AND type='consultation' AND closes_at >= :now", p
    )
    planning_month = db.one("SELECT count(*) AS n FROM items WHERE type='planning' AND published_at >= :past30", p)
    src = db.one("SELECT count(*) AS n, max(last_run_at) AS updated FROM sources WHERE last_ok=1")
    return {
        "counts": counts,
        "open_consultations": open_consult["n"] if open_consult else 0,
        "planning_last_30_days": planning_month["n"] if planning_month else 0,
        "sources": src["n"] if src else 0,
        "councils": len(COUNCILS),
        "updated_at": src["updated"] if src else None,
    }


def councils() -> list[dict]:
    p = _params()
    out = []
    for c in COUNCILS:
        counts = {}
        for t in TYPES:
            row = db.one(
                f"SELECT count(*) AS n FROM items WHERE hidden=0 AND council_slug=:c AND type=:t AND {RELEVANCE_SQL[t]}",
                {**p, "c": c.slug, "t": t},
            )
            counts[t] = row["n"] if row else 0
        out.append(
            {"slug": c.slug, "name": c.short, "official_name": c.name, "website": c.website, "item_counts": counts}
        )
    return out


def council(slug: str) -> dict | None:
    c = BY_SLUG.get(slug)
    if not c:
        return None
    meetings = list_items(type="council_meeting", council=slug, limit=500)["items"]
    now = _now_iso()
    return {
        "slug": c.slug,
        "name": c.short,
        "official_name": c.name,
        "website": c.website,
        "deas": geo.deas_for_council(slug),
        "meetings": {
            "upcoming": sorted([m for m in meetings if (m["starts_at"] or "") >= now], key=lambda m: m["starts_at"]),
            "recent": sorted(
                [m for m in meetings if (m["starts_at"] or "") < now], key=lambda m: m["starts_at"], reverse=True
            ),
        },
        "councillors": db.cache_get(f"reps:councillors:{slug}") or [],
        "item_counts": next(x["item_counts"] for x in councils() if x["slug"] == slug),
        "planning": list_items(type="planning", council=slug, limit=10)["items"],
        "roadworks": list_items(type="roadworks", council=slug, limit=10)["items"],
        "events": list_items(type="event", council=slug, limit=10)["items"],
        "consultations": list_items(type="consultation", council=slug, status="open", limit=10)["items"],
    }


def topic_list() -> list[dict]:
    rows = db.query(
        "SELECT value AS slug, count(*) AS n FROM items, json_each(items.topics) WHERE hidden=0 GROUP BY value"
    )
    counts = {r["slug"]: r["n"] for r in rows}
    return [{"slug": s, "label": topics.label(s), "count": counts.get(s, 0)} for s in topics.TOPICS]


def source_list() -> list[dict]:
    from .sources import REGISTRY

    rows = {r["id"]: r for r in db.query("SELECT * FROM sources")}
    out = []
    for s in REGISTRY.values():
        if s.id == "community":
            continue
        r = rows.get(s.id)
        out.append(
            {
                "id": s.id,
                "name": s.name,
                "url": s.url,
                "type": s.kind,
                "group": s.group,
                "last_run_at": r["last_run_at"] if r else None,
                "last_ok": bool(r["last_ok"]) if r else None,
                "item_count": r["last_count"] if r else 0,
                "error": r["last_error"] if r else None,
            }
        )
    return out


def map_geojson(
    types: str | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    res = list_items(type=types or ",".join(TYPES), limit=100_000)["items"]
    feats = []
    for i in res:
        loc = i["location"]
        if not loc:
            continue
        if bbox and not (bbox[0] <= loc["lng"] <= bbox[2] and bbox[1] <= loc["lat"] <= bbox[3]):
            continue
        when = i["starts_at"] or i["published_at"] or i["closes_at"] or ""
        if date_from and when and when < date_from:
            continue
        if date_to and when and when > date_to:
            continue
        feats.append(
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [loc["lng"], loc["lat"]]}, "properties": i}
        )
    return {"type": "FeatureCollection", "features": feats}


def corrections() -> list[dict]:
    rows = db.query(
        "SELECT r.id, r.item_id, r.public_note, r.resolved_at, i.title FROM reports r "
        "LEFT JOIN items i ON i.id=r.item_id WHERE r.status='resolved' AND r.public_note IS NOT NULL "
        "ORDER BY r.resolved_at DESC LIMIT 200"
    )
    return [dict(r) for r in rows]


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
