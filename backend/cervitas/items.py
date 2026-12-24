"""The normalised Item every source produces, plus upsert, serialisation and status rules."""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from dateutil import parser as dtparser

from . import db, geo, topics
from .councils import as_ref

TYPES = ("consultation", "planning", "roadworks", "policing", "council_meeting", "event", "funding")
TYPE_LABELS = {
    "consultation": "Have your say",
    "planning": "Planning",
    "roadworks": "Roadworks",
    "policing": "Policing & safety",
    "council_meeting": "Council meetings",
    "event": "Events",
    "funding": "Funding",
}


@dataclass
class Item:
    source_id: str
    external_id: str
    type: str
    title: str
    url: str
    summary: str = ""
    body: str = ""
    published_at: str | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    closes_at: str | None = None
    status_raw: str | None = None
    lat: float | None = None
    lng: float | None = None
    location_label: str | None = None
    council_slug: str | None = None
    dea: str | None = None
    topics: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    # Set True to skip automatic place-name geolocation (e.g. NI-wide consultations)
    no_geocode: bool = False

    @property
    def id(self) -> str:
        return hashlib.sha1(f"{self.source_id}|{self.external_id}".encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- text helpers

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def clean_text(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", s, flags=re.I)
    s = html.unescape(_TAG.sub(" ", s)).replace("\xa0", " ")
    lines = [_WS.sub(" ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def truncate(s: str, n: int = 280) -> str:
    s = _WS.sub(" ", s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].rstrip(",;:-–")
    return cut + "…"


def to_iso(value: Any, *, dayfirst: bool = True, default_tz=UTC) -> str | None:
    """Parse a date/time from almost any format into ISO-8601 (UTC)."""
    if value in (None, "", "n/a"):
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = dtparser.parse(str(value), dayfirst=dayfirst, fuzzy=True)
        except (ValueError, OverflowError):
            return None
    if dt.tzinfo is None:
        # NI local time ~= UTC for our purposes (date-level accuracy); keep it simple
        dt = dt.replace(tzinfo=default_tz)
    if not (2000 <= dt.year <= 2100):
        return None
    return dt.astimezone(UTC).replace(microsecond=0).isoformat()


def now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- upsert


def _finalise(it: Item) -> Item:
    it.title = truncate(clean_text(it.title), 300) or "(untitled)"
    if it.body:
        it.body = it.body.strip()
    it.summary = truncate(clean_text(it.summary) or clean_text(it.body), 320)
    # Locate: explicit coords > postcode in text > named place in title/body
    if it.lat is None and not it.no_geocode:
        text = f"{it.title}\n{it.location_label or ''}"
        if it.type in ("event", "planning", "roadworks"):
            # Only for these is a postcode in the body likely to be *where* it happens
            # (consultations etc. carry the publisher's office address).
            text += "\n" + clean_text(it.body)[:600]
        pc = geo.find_postcode(text)
        hit = geo.lookup_postcode(pc) if pc else None
        if hit and hit.get("lat"):
            it.lat, it.lng = hit["lat"], hit["lng"]
            it.location_label = it.location_label or pc
        else:
            loc = geo.locate_text(f"{it.title}\n{it.location_label or ''}")
            if loc:
                it.lat, it.lng, label = loc
                it.location_label = it.location_label or label
    if it.lat is not None and it.lng is not None and not geo.in_ni(it.lat, it.lng):
        it.lat = it.lng = None
    if it.lat is not None and it.lng is not None:
        it.council_slug = it.council_slug or geo.council_at(it.lat, it.lng)
        it.dea = it.dea or geo.dea_at(it.lat, it.lng)
    if not it.topics:
        it.topics = topics.classify(f"{it.title} {it.summary} {clean_text(it.body)[:1500]}", it.type)
    return it


def _hash(it: Item) -> str:
    payload = json.dumps(
        [it.title, it.summary, it.body, it.starts_at, it.ends_at, it.closes_at, it.status_raw, it.extra],
        sort_keys=True,
        default=str,
    )
    return hashlib.sha1(payload.encode()).hexdigest()


def upsert(items: list[Item], *, hidden_by_default: bool = False) -> int:
    """Insert or update items; returns number of rows touched."""
    ts = db.now_iso()
    n = 0
    with db.tx() as c:
        for raw in items:
            it = _finalise(raw)
            h = _hash(it)
            existing = c.execute("SELECT id, content_hash, enriched FROM items WHERE id=?", (it.id,)).fetchone()
            if existing and existing["content_hash"] == h:
                c.execute("UPDATE items SET last_seen_at=? WHERE id=?", (ts, it.id))
                n += 1
                continue
            row = (
                it.id,
                it.source_id,
                it.external_id,
                it.type,
                it.title,
                it.summary,
                it.body,
                it.url,
                it.published_at,
                it.starts_at,
                it.ends_at,
                it.closes_at,
                it.status_raw,
                it.lat,
                it.lng,
                it.location_label,
                it.council_slug,
                it.dea,
                json.dumps(it.topics),
                json.dumps(it.extra, default=str),
                h,
            )
            if existing:
                c.execute(
                    """UPDATE items SET source_id=?, external_id=?, type=?, title=?, summary=?, body=?, url=?,
                       published_at=?, starts_at=?, ends_at=?, closes_at=?, status_raw=?, lat=?, lng=?,
                       location_label=?, council_slug=?, dea=?, topics=?, extra=?, content_hash=?,
                       enriched=0, last_seen_at=?, updated_at=? WHERE id=?""",
                    (*row[1:], ts, ts, it.id),
                )
            else:
                c.execute(
                    """INSERT INTO items(id, source_id, external_id, type, title, summary, body, url, published_at,
                       starts_at, ends_at, closes_at, status_raw, lat, lng, location_label, council_slug, dea,
                       topics, extra, content_hash, hidden, first_seen_at, last_seen_at, updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (*row, 1 if hidden_by_default else 0, ts, ts, ts),
                )
            c.execute("DELETE FROM items_fts WHERE id=?", (it.id,))
            c.execute(
                "INSERT INTO items_fts(id,title,summary,body) VALUES(?,?,?,?)",
                (it.id, it.title, it.summary, clean_text(it.body)[:5000]),
            )
            n += 1
    return n


# --------------------------------------------------------------------------- serialisation


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def compute_status(row) -> str | None:
    t = row["type"]
    n = now()
    starts, ends, closes = _dt(row["starts_at"]), _dt(row["ends_at"]), _dt(row["closes_at"])
    raw = (row["status_raw"] or "").lower()
    if t in ("consultation", "funding"):
        if closes:
            return "open" if closes >= n else "closed"
        if "closed" in raw or "archived" in raw:
            return "closed"
        if "forthcoming" in raw or "upcoming" in raw:
            return "upcoming"
        return "open"
    if t in ("event", "council_meeting"):
        if starts:
            end = ends or starts
            if starts > n:
                return "upcoming"
            return "current" if end.date() >= n.date() else "past"
        return None
    if t == "roadworks":
        if starts and starts > n:
            return "upcoming"
        if ends and ends < n:
            return "past"
        return "current"
    if t == "planning":
        if row["extra"] and '"decision"' in row["extra"]:
            ex = json.loads(row["extra"])
            if ex.get("decision"):
                return "closed"
        return "open"
    return None


# Keys in `extra` that only editors may see (never in the public API or the static export).
PRIVATE_EXTRA = ("contact_email",)


def _location(lat: float, lng: float, label: str) -> dict:
    loc: dict = {"lat": lat, "lng": lng, "label": label}
    town = geo.approx_place(lat, lng)
    if town:
        # Only placed at a town centre because the text named the town: never show a distance for it.
        loc["approx"] = town
    return loc


def serialise(row, *, with_body: bool = False, private: bool = False) -> dict:
    from .sources import SOURCE_NAMES  # local import avoids a cycle

    d: dict[str, Any] = {
        "id": row["id"],
        "type": row["type"],
        "title": row["title"],
        "summary": row["summary"] or "",
        "url": row["url"],
        "source": {"id": row["source_id"], "name": SOURCE_NAMES.get(row["source_id"], row["source_id"])},
        "published_at": row["published_at"],
        "starts_at": row["starts_at"],
        "ends_at": row["ends_at"],
        "closes_at": row["closes_at"],
        "status": compute_status(row),
        "location": (
            _location(row["lat"], row["lng"], row["location_label"] or "") if row["lat"] is not None else None
        ),
        "council": as_ref(row["council_slug"]),
        "dea": row["dea"],
        "topics": json.loads(row["topics"] or "[]"),
        "extra": json.loads(row["extra"] or "{}"),
    }
    if not private:
        for k in PRIVATE_EXTRA:
            d["extra"].pop(k, None)
    if with_body:
        d["body"] = row["body"] or ""
    return d


def relocate() -> int:
    """Re-place notices whose point is only a town-centre guess (or missing), after gazetteer fixes.

    Never touches a point that came from a postcode or the source itself."""
    changed = 0
    rows = db.query(
        "SELECT id, type, title, body, location_label, lat, lng FROM items "
        "WHERE type IN ('planning', 'roadworks', 'event') OR lat IS NOT NULL"
    )
    for r in rows:
        was_guess = r["lat"] is None or geo.approx_place(r["lat"], r["lng"]) is not None
        if not was_guess:
            continue
        text = f"{r['title']}\n{r['location_label'] or ''}"
        pc = (
            geo.find_postcode(text + "\n" + clean_text(r["body"])[:600])
            if r["type"] in ("event", "planning", "roadworks")
            else None
        )
        hit = geo.lookup_postcode(pc) if pc else None
        loc = (hit["lat"], hit["lng"]) if hit and hit.get("lat") else (geo.locate_text(text) or (None, None))[:2]
        lat, lng = loc
        if lat is None and r["lat"] is not None:
            lat, lng = None, None  # the old guess named a town the text doesn't actually mention
        if (lat, lng) == (r["lat"], r["lng"]):
            continue
        if lat is not None and not geo.in_ni(lat, lng):
            continue
        council = geo.council_at(lat, lng) if lat is not None and lng is not None else None
        dea = geo.dea_at(lat, lng) if lat is not None and lng is not None else None
        with db.tx() as conn:
            conn.execute(
                "UPDATE items SET lat=?, lng=?, dea=coalesce(?, dea), council_slug=coalesce(council_slug, ?) WHERE id=?",
                (lat, lng, dea, council, r["id"]),
            )
        changed += 1
    return changed
