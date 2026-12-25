"""Static JSON export so the whole read side can be served from GitHub Pages.

Layout (under OUT, normally site/data):
  stats.json  councils.json  councils/<slug>.json  topics.json  sources.json  corrections.json
  items/<type>.json        every current item of that type (no body), for client-side filtering
  item/<id>.json           one item with body + related
  map.geojson              all mappable items
  boundaries/{councils,deas,assembly}.geojson
  places.json             town/village centres: [name, lat, lng, population]
  reps.json                MPs/MLAs/councillors keyed by area, so postcode -> reps works in the browser
  meta.json                export time + counts

Subscriber data is never exported.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import db, geo, queries
from .councils import COUNCILS
from .items import TYPES

SAMPLE_POSTCODES = {
    "antrim-newtownabbey": "BT36 5DZ",
    "ards-north-down": "BT20 4BT",
    "armagh-banbridge-craigavon": "BT61 7DY",
    "belfast": "BT1 5GS",
    "causeway-coast-glens": "BT52 1EY",
    "derry-strabane": "BT48 6DQ",
    "fermanagh-omagh": "BT74 7BA",
    "lisburn-castlereagh": "BT28 1XP",
    "mid-east-antrim": "BT42 1AA",
    "mid-ulster": "BT80 8DT",
    "newry-mourne-down": "BT34 1DQ",
}


def _round_coords(obj, places: int = 5):
    if isinstance(obj, float):
        return round(obj, places)
    if isinstance(obj, list):
        return [_round_coords(v, places) for v in obj]
    if isinstance(obj, dict):
        return {
            k: _round_coords(v, places) if k in ("coordinates", "geometry", "features") else v for k, v in obj.items()
        }
    return obj


# Fields only the item page shows (it loads each item's own file), so the map download can skip them.
_MAP_DROP_EXTRA = {
    "received",
    "source_title",
    "application_status",
    "application_type",
    "decision_date",
    "documents",
    "respond_url",
    "source_topics",
    "activity_type",
    "local_areas",
    "audience",
    "source_summary",
    "who_affected",
}


def _slim_map(fc: dict) -> dict:
    # Planned roadworks placed only at a town centre would pile up on the map; they stay in lists and areas.
    fc["features"] = [f for f in fc["features"] if not (f["properties"].get("extra") or {}).get("approx_location")]
    for f in fc["features"]:
        p = f["properties"]
        p["extra"] = {k: v for k, v in (p.get("extra") or {}).items() if k not in _MAP_DROP_EXTRA}
        if p.get("summary") and len(p["summary"]) > 330:  # the map's details card shows 320 characters
            p["summary"] = p["summary"][:330]
    return fc


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(queries.dumps(obj), encoding="utf-8")


def run(out: Path) -> dict:
    if (out / "item").exists():
        shutil.rmtree(out / "item")
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    ids: set[str] = set()
    for t in TYPES:
        res = queries.list_items(type=t, limit=1_000_000)["items"]
        _write(out / "items" / f"{t}.json", res)
        counts[t] = len(res)
        ids.update(i["id"] for i in res)

    for row in db.query("SELECT id FROM items WHERE hidden IN (0,2)"):
        if row["id"] in ids:
            it = queries.get_item(row["id"])
            if it:
                _write(out / "item" / f"{row['id']}.json", it)

    _write(out / "stats.json", queries.stats())
    _write(out / "councils.json", queries.councils())
    for c in COUNCILS:
        _write(out / "councils" / f"{c.slug}.json", queries.council(c.slug))
    _write(out / "topics.json", queries.topic_list())
    _write(out / "sources.json", queries.source_list())
    from . import health

    _write(out / "health.json", health.export())
    from . import bins

    for c in COUNCILS:
        _write(out / "bins" / f"{c.slug}.json", bins.export(c.slug))
    _write(out / "corrections.json", queries.corrections())
    _write(out / "map.geojson", _slim_map(queries.map_geojson()))
    for kind in ("councils", "deas", "assembly"):
        # Five decimal places is about a metre: plenty for boundaries, and less than half the download.
        fc = json.loads(geo.boundaries_path(kind).read_text(encoding="utf-8"))
        _write(out / "boundaries" / f"{kind}.geojson", _round_coords(fc))
    # Town and village centres (tidied names), so the static site can name your area
    _write(out / "places.json", geo.place_centres())

    reps = {
        "mps": db.cache_get("reps:mps") or [],
        "mlas": db.cache_get("reps:mlas") or [],
        "councillors": {c.slug: db.cache_get(f"reps:councillors:{c.slug}") or [] for c in COUNCILS},
    }
    _write(out / "reps.json", reps)
    # Sample digests, one per council (the website's "see the email" preview). Uses a central postcode.
    from . import digest

    (out / "email").mkdir(parents=True, exist_ok=True)
    for slug, pc in SAMPLE_POSTCODES.items():
        try:
            (out / "email" / f"{slug}.html").write_text(digest.for_postcode(pc, sample=True)[1], encoding="utf-8")
        except Exception:  # postcode lookups can fail offline; previews are optional
            continue
    meta = {"exported_at": db.now_iso(), "counts": counts, "item_files": len(ids)}
    _write(out / "meta.json", meta)
    return meta
