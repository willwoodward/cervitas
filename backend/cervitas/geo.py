"""Geography: postcodes, council/DEA boundaries and a gazetteer of NI towns & villages.

Boundaries come from OSNI Open Data (Local Government Districts 2012, District Electoral
Areas 2012). The gazetteer comes from NISRA/DfI "Settlement Development Limits 2015".
Postcodes are resolved with postcodes.io (free, covers BT postcodes).
"""

from __future__ import annotations

import json
import math
import re
import threading
from functools import lru_cache
from pathlib import Path

from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import Point, mapping, shape
from shapely.geometry.base import BaseGeometry

from . import config, db, http
from .councils import COUNCILS, Council, match

RAW = {
    "lgd": (
        "lgd2012.geojson",
        "https://admin.opendatani.gov.uk/dataset/76fa160c-f473-4006-bd73-31849b6f1160/resource/"
        "eb287b2c-9213-4501-bcb0-c4525a34c65b/download/osni_open_data_largescale_boundaries_local_government_districts_2012.geojson",
    ),
    "dea": (
        "dea2012.geojson",
        "https://admin.opendatani.gov.uk/dataset/02e0efc8-fa81-4b90-9213-a3da5934db0d/resource/"
        "fa6e390a-9150-4b47-8a8a-a78a9603914d/download/osni_open_data_largescale_boundaries_district_electoral_areas_2012.geojson",
    ),
    "pc2008": (
        "pc2008.geojson",
        "https://admin.opendatani.gov.uk/dataset/2b45ee6a-2c7a-4729-b6dc-0eb0b0361cc7/resource/"
        "49f7a199-6790-413a-a209-f4e077b5eab2/download/osni_open_data_largescale_boundaries_parliamentary_constituencies_2008.geojson",
    ),
    "settlements": (
        "settlements2015.geojson",
        "https://admin.opendatani.gov.uk/dataset/e3757f15-4833-496f-882a-8968c98f3cb4/resource/"
        "a1daf6e3-83da-4729-b444-84c7cfca18cc/download/settlements-2015.json",
    ),
}
BOUNDARIES_OUT = config.DATA_DIR / "boundaries"

# Rough bounding box of Northern Ireland, for sanity checks
NI_BBOX = (-8.3, 53.9, -5.3, 55.4)


def in_ni(lat: float | None, lng: float | None) -> bool:
    if lat is None or lng is None:
        return False
    return NI_BBOX[1] <= lat <= NI_BBOX[3] and NI_BBOX[0] <= lng <= NI_BBOX[2]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# --------------------------------------------------------------------------- setup


def download_raw(force: bool = False) -> None:
    for fname, url in RAW.values():
        p = config.RAW_DIR / fname
        if p.exists() and p.stat().st_size > 10_000 and not force:
            continue
        r = http.get(url, timeout=300)
        p.write_bytes(r.content)


def _strip_z(geom: dict) -> dict:
    def fix(c):
        if isinstance(c[0], (int, float)):
            return c[:2]
        return [fix(x) for x in c]

    return {"type": geom["type"], "coordinates": fix(geom["coordinates"])}


def build_boundaries() -> None:
    """Simplify the large OSNI files into small GeoJSON for the API and for lookups."""
    BOUNDARIES_OUT.mkdir(exist_ok=True)
    lgd = json.loads((config.RAW_DIR / RAW["lgd"][0]).read_text())
    councils_out = []
    council_shapes: list[tuple[Council, BaseGeometry]] = []
    for f in lgd["features"]:
        c = match(f["properties"]["LGDNAME"])
        if not c:
            raise RuntimeError(f"Unknown council in boundary file: {f['properties']}")
        g = shape(_strip_z(f["geometry"])).buffer(0)
        council_shapes.append((c, g))
        councils_out.append(
            {
                "type": "Feature",
                "properties": {"slug": c.slug, "name": c.short, "code": f["properties"].get("LGDCode")},
                "geometry": mapping(g.simplify(0.0015, preserve_topology=True)),
            }
        )
    (BOUNDARIES_OUT / "councils.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": councils_out})
    )

    dea = json.loads((config.RAW_DIR / RAW["dea"][0]).read_text())
    deas_out = []
    for f in dea["features"]:
        g = shape(_strip_z(f["geometry"])).buffer(0)
        pt = g.representative_point()
        council = next((c for c, cg in council_shapes if cg.contains(pt)), None)
        name = f["properties"].get("FinalR_DEA") or f["properties"].get("DEA") or "Unknown"
        deas_out.append(
            {
                "type": "Feature",
                "properties": {
                    "name": name.strip(),
                    "council_slug": council.slug if council else None,
                    "council": council.short if council else None,
                },
                "geometry": mapping(g.simplify(0.0008, preserve_topology=True)),
            }
        )
    (BOUNDARIES_OUT / "deas.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": deas_out}))

    # NI Assembly constituencies (= 2008 Westminster boundaries; the Assembly has not adopted the 2024 ones)
    pc = json.loads((config.RAW_DIR / RAW["pc2008"][0]).read_text())
    ac_out = []
    for f in pc["features"]:
        props = f["properties"]
        name = next(
            (
                v
                for k, v in props.items()
                if k.upper() in ("PC_NAME", "PCNAME", "NAME", "PC_NAME_2008") and isinstance(v, str)
            ),
            None,
        ) or next(v for v in props.values() if isinstance(v, str))
        g = shape(_strip_z(f["geometry"])).buffer(0)
        ac_out.append(
            {
                "type": "Feature",
                "properties": {"name": name.strip().title().replace(" And ", " and ")},
                "geometry": mapping(g.simplify(0.0015, preserve_topology=True)),
            }
        )
    (BOUNDARIES_OUT / "assembly.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": ac_out}))

    # Gazetteer: settlement centroids, transformed from Irish Grid to WGS84
    st = json.loads((config.RAW_DIR / RAW["settlements"][0]).read_text())
    to_wgs = Transformer.from_crs("EPSG:29902", "EPSG:4326", always_xy=True)
    places = []
    for f in st["features"]:
        g = shape(f["geometry"])
        c = g.centroid
        lng, lat = to_wgs.transform(c.x, c.y)
        raw_name = f["properties"]["Name"]
        for part in raw_name.split("/"):
            name = re.sub(r"\(.*?\)", "", part).strip().title()
            name = name.replace("'S", "'s")
            if len(name) < 3:
                continue
            places.append(
                {
                    "name": name,
                    "lat": round(lat, 5),
                    "lng": round(lng, 5),
                    "band": f["properties"].get("Band"),
                    "pop": f["properties"].get("UR_ex") or 0,
                }
            )
    # Add council-area towns/cities that the settlements file names differently
    (BOUNDARIES_OUT / "places.json").write_text(json.dumps(places))
    _load.cache_clear()


# --------------------------------------------------------------------------- lookups


class _Geo:
    def __init__(self) -> None:
        cj = json.loads((BOUNDARIES_OUT / "councils.geojson").read_text())
        dj = json.loads((BOUNDARIES_OUT / "deas.geojson").read_text())
        self.council_geoms = [shape(f["geometry"]) for f in cj["features"]]
        self.council_props = [f["properties"] for f in cj["features"]]
        self.dea_geoms = [shape(f["geometry"]) for f in dj["features"]]
        self.dea_props = [f["properties"] for f in dj["features"]]
        aj = json.loads((BOUNDARIES_OUT / "assembly.geojson").read_text())
        self.ac_geoms = [shape(f["geometry"]) for f in aj["features"]]
        self.ac_props = [f["properties"] for f in aj["features"]]
        self.ac_tree = STRtree(self.ac_geoms)
        self.council_tree = STRtree(self.council_geoms)
        self.dea_tree = STRtree(self.dea_geoms)
        self.places = _tidy_places(json.loads((BOUNDARIES_OUT / "places.json").read_text()))
        # Biggest settlement wins on duplicate names (e.g. two "Annaghmore"s)
        by_name: dict[str, dict] = {}
        for p in sorted(self.places, key=lambda p: p["pop"]):
            by_name[p["name"].lower()] = p
        self.place_by_name = by_name
        self.place_by_point = {(round(p["lat"], 4), round(p["lng"], 4)): p["name"] for p in by_name.values()}
        names = sorted((n for n in by_name if len(n) >= 4 and n not in _AMBIGUOUS_PLACES), key=len, reverse=True)
        self.place_re = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b", re.I)


# NISRA's settlement names, as people actually say them. "Metropolitan X" is X's suburban fringe.
_RENAME = {
    "Belfast City": "Belfast",
    "Derry City": "Derry~Londonderry",
    "Lisburn City": "Lisburn",
    "Omagh Town": "Omagh",
    "Clogh Mills": "Cloughmills",
    "Craigavon Urban Area Including Aghacommon": "Craigavon",
    "Hillsborough And Culcavy": "Hillsborough",
    "Metropolitan Newtownabbey": "Newtownabbey",
    "Metropolitan Castlereagh": "Castlereagh",
    "Metropolitan Lisburn": "Lisburn",
}
# Extra names that should find the same place in free text.
_ALIASES = {"Derry~Londonderry": ["Londonderry", "Derry City"]}


def _tidy_places(places: list[dict]) -> list[dict]:
    out = []
    for p in places:
        p = {**p, "name": _RENAME.get(p["name"], p["name"])}
        out.append(p)
        for alias in _ALIASES.get(p["name"], []):
            out.append({**p, "name": alias, "alias_of": p["name"]})
    return out


# Settlement names that are also common English words or street-name parts.
_AMBIGUOUS_PLACES = {
    "acton",
    "the",
    "moy",
    "derry",
    "down",
    "orchard",
    "glebe",
    "lisnaskea road",
    "newtown",
    "milltown",
    "hilltown",
    "ardmore",
    "mountfield",
    "loughgall road",
    "springfield",
    "mill",
    "the loup",
    "the rock",
    "the bush",
    "the diamond",
    "station",
    "cross",
    "corner",
    "park",
    "maze",
    "hall",
    "ford",
    "gate",
    "bridge",
    "spa",
    "the birches",
    "the sheddings",
    "ballinderry",
    "annaghmore",
    "ardboe",
    "dunloy road",
    "moneyreagh",
    "mullaghbawn",
    "lower",
    "upper",
}

_lock = threading.Lock()


@lru_cache(maxsize=1)
def _load() -> _Geo:
    with _lock:
        if not (BOUNDARIES_OUT / "assembly.geojson").exists():
            download_raw()
            build_boundaries()
        return _Geo()


def boundaries_path(kind: str) -> Path:
    _load()
    return BOUNDARIES_OUT / f"{kind}.geojson"


def council_at(lat: float, lng: float) -> str | None:
    g = _load()
    pt = Point(lng, lat)
    for i in g.council_tree.query(pt):
        if g.council_geoms[i].contains(pt):
            return g.council_props[i]["slug"]
    # Points just offshore / on the boundary: nearest polygon within ~2km
    i = g.council_tree.nearest(pt)
    if i is not None and g.council_geoms[i].distance(pt) < 0.03:
        return g.council_props[i]["slug"]
    return None


def dea_at(lat: float, lng: float) -> str | None:
    g = _load()
    pt = Point(lng, lat)
    for i in g.dea_tree.query(pt):
        if g.dea_geoms[i].contains(pt):
            return g.dea_props[i]["name"]
    return None


def assembly_constituency_at(lat: float, lng: float) -> str | None:
    g = _load()
    pt = Point(lng, lat)
    for i in g.ac_tree.query(pt):
        if g.ac_geoms[i].contains(pt):
            return g.ac_props[i]["name"]
    return None


def deas_for_council(slug: str) -> list[str]:
    g = _load()
    return sorted(p["name"] for p in g.dea_props if p["council_slug"] == slug)


def find_places(text: str) -> list[dict]:
    """Return gazetteer places mentioned in free text, most populous first."""
    if not text:
        return []
    g = _load()
    found: dict[str, dict] = {}
    for m in g.place_re.finditer(text):
        key = m.group(1).lower()
        if key in g.place_by_name:
            found[key] = g.place_by_name[key]
    return sorted(found.values(), key=lambda p: -p["pop"])


def place(name: str) -> dict | None:
    return _load().place_by_name.get(name.lower().strip())


def place_centres() -> list[list]:
    return [
        [p["name"], p["lat"], p["lng"], p["pop"] or 0] for p in _load().place_by_name.values() if not p.get("alias_of")
    ]


def nearest_place(lat: float, lng: float, max_km: float = 6.0) -> str | None:
    """The closest town or village (by settlement centre) to a point, if one is reasonably near."""
    best, best_d = None, max_km
    for p in _load().place_by_name.values():
        if p.get("alias_of"):
            continue
        d = haversine_km(lat, lng, p["lat"], p["lng"])
        # A point is usually much nearer its own village's centre than a big town's, but a big
        # town's centre can sit 2-3 km from homes inside it: give bigger places a little reach.
        d -= min(1.5, (p["pop"] or 0) / 20000)
        if d < best_d:
            best, best_d = p["name"], d
    return best


def approx_place(lat: float | None, lng: float | None) -> str | None:
    """If this point is a gazetteer town centre (a text-match fallback, not a real address), the town's name."""
    if lat is None or lng is None:
        return None
    try:
        return _load().place_by_point.get((round(lat, 4), round(lng, 4)))
    except FileNotFoundError:
        return None


def locate_text(text: str) -> tuple[float, float, str] | None:
    """Best-guess point for a piece of text that names a town/village."""
    places = find_places(text)
    if not places:
        return None
    # Prefer the smallest named place: "Gracehill, Ballymena" -> Gracehill
    best = min(places[:3], key=lambda p: p["pop"] or 10**9)
    return best["lat"], best["lng"], best.get("alias_of", best["name"])


# --------------------------------------------------------------------------- postcodes

POSTCODE_RE = re.compile(r"\bBT\s?\d{1,2}\s?\d[A-Z]{2}\b", re.I)


def normalise_postcode(pc: str) -> str:
    pc = re.sub(r"\s+", "", pc.upper())
    return f"{pc[:-3]} {pc[-3:]}" if len(pc) > 3 else pc


def find_postcode(text: str) -> str | None:
    m = POSTCODE_RE.search(text or "")
    return normalise_postcode(m.group(0)) if m else None


def _pc_summary(r: dict) -> dict:
    return {
        "postcode": r["postcode"],
        "lat": r.get("latitude"),
        "lng": r.get("longitude"),
        "council_name": r.get("admin_district"),
        "ward": r.get("admin_ward"),
        "constituency": r.get("parliamentary_constituency_2024") or r.get("parliamentary_constituency"),
    }


def lookup_postcode(pc: str) -> dict | None:
    pc = normalise_postcode(pc)
    key = f"pc:{pc}"
    hit = db.cache_get(key, max_age_s=90 * 86400)
    if hit is not None:
        return hit or None
    try:
        r = http.get_json(f"https://api.postcodes.io/postcodes/{pc.replace(' ', '')}")["result"]
        out = _pc_summary(r)
    except Exception:
        # Terminated postcodes (common on old planning addresses)
        try:
            r = http.get_json(f"https://api.postcodes.io/terminated_postcodes/{pc.replace(' ', '')}")["result"]
            out = {
                "postcode": pc,
                "lat": r.get("latitude"),
                "lng": r.get("longitude"),
                "council_name": None,
                "ward": None,
                "constituency": None,
            }
        except Exception:
            out = {}
    db.cache_set(key, out)
    return out or None


def lookup_postcodes(pcs: list[str]) -> dict[str, dict]:
    """Bulk resolve (100 per request), using the cache where possible."""
    out: dict[str, dict] = {}
    todo = []
    for pc in {normalise_postcode(p) for p in pcs if p}:
        hit = db.cache_get(f"pc:{pc}", max_age_s=90 * 86400)
        if hit is not None:
            if hit:
                out[pc] = hit
        else:
            todo.append(pc)
    for i in range(0, len(todo), 100):
        chunk = todo[i : i + 100]
        try:
            res = http.post("https://api.postcodes.io/postcodes", json={"postcodes": chunk}).json()["result"]
        except Exception:
            continue
        for row in res:
            pc = normalise_postcode(row["query"])
            val = _pc_summary(row["result"]) if row.get("result") else {}
            db.cache_set(f"pc:{pc}", val)
            if val:
                out[pc] = val
    return out


def outcode_centroid(outcode: str) -> tuple[float, float] | None:
    key = f"outcode:{outcode.upper()}"
    hit = db.cache_get(key)
    if hit is not None:
        return tuple(hit) if hit else None  # type: ignore[return-value]
    try:
        r = http.get_json(f"https://api.postcodes.io/outcodes/{outcode}")["result"]
        val = [r["latitude"], r["longitude"]]
    except Exception:
        val = []
    db.cache_set(key, val)
    return tuple(val) if val else None  # type: ignore[return-value]


def all_councils() -> list[Council]:
    return COUNCILS
