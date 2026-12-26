"""Libraries NI events. Each branch library's page has an events table (name, details, start, end,
booking); the site-wide events page only links to these. Branch pages come from the sitemap.

Only one-off events are kept (three weeks or shorter: a Burns Night reading, a science session, an
exhibition). The weekly groups (Rhythm and Rhyme, Knit and Natter, Lego Club...) run for a year or more at
nearly every branch, and listed one by one they'd bury everything else on the events page.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .. import geo, http
from ..items import Item, to_iso
from .base import Source, log, register
from .councils_web import price_of

BASE = "https://www.librariesni.org.uk"
LONDON = ZoneInfo("Europe/London")
MAX_DAYS = 21  # longer than this is a regular group, not an event


def branch_urls(sitemap_xml: str) -> list[str]:
    """Branch pages are /libraries/<region>/<branch>/ (region pages are one level up)."""
    urls = re.findall(r"<loc>(https://www\.librariesni\.org\.uk/libraries/[^/<]+/[^/<]+/)</loc>", sitemap_xml)
    # Branches end "-library" (about 96); the rest are mobile library timetables and service pages.
    skip = ("/mobile-libraries/", "/libraries-making-a-difference/")
    return sorted({u for u in urls if u.rstrip("/").endswith("library") and not any(k in u for k in skip)})


def parse_when(text: str) -> datetime | None:
    t = " ".join(text.split()).lower().replace("12 noon", "12:00pm").replace("12 midnight", "12:00am")
    for fmt in ("%d/%m/%Y %I:%M%p", "%d/%m/%Y %I%p", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, fmt).replace(tzinfo=LONDON)
        except ValueError:
            continue
    return None


def parse_branch(html: str, url: str, today: datetime | None = None) -> tuple[dict, list[dict]]:
    """The library (name, address, postcode) and its one-off events still to come."""
    doc = HTMLParser(html)
    title = doc.css_first("title")
    name = (title.text(strip=True) if title else "").split(" - ")[0].strip() or "Library"
    text = " ".join(doc.body.text(separator=" ").split()) if doc.body else ""
    m = re.search(r"Address\s+(.{5,120}?)\b(BT\d{1,2}\s*\d[A-Z]{2})\b", text)
    library = {
        "name": name,
        "address": (re.sub(r"\b(\w+) \1\b", r"\1", m.group(1).strip(" ,-")) + " " + m.group(2)) if m else None,
        "postcode": geo.normalise_postcode(m.group(2)) if m else None,
        "url": url,
    }
    now = today or datetime.now(UTC)
    events = []
    for tr in doc.css("#mainEventListTable tbody tr"):
        cells = [" ".join(td.text(separator=" ").split()) for td in tr.css("td")]
        if len(cells) < 4 or not cells[0]:
            continue
        start, end = parse_when(cells[2]), parse_when(cells[3])
        if not start:
            continue
        end = end or start
        if end - start > timedelta(days=MAX_DAYS) or end < now:
            continue
        events.append({"title": cells[0], "details": cells[1], "start": start, "end": end})
    return library, events


def fetch() -> Iterable[Item]:
    urls = branch_urls(http.get(f"{BASE}/sitemap.xml").text)
    pages: list[tuple[dict, list[dict]]] = []
    for u in urls:
        try:
            pages.append(parse_branch(http.get(u).text, u))
        except Exception as e:  # one branch page failing mustn't lose the rest
            log.info("libraries: %s failed: %s", u, e)
    if not pages:
        raise RuntimeError("no Libraries NI branch pages could be read")
    where = geo.lookup_postcodes([lib["postcode"] for lib, _ in pages if lib["postcode"]])
    for lib, events in pages:
        pc = where.get(lib["postcode"] or "") or {}
        lat, lng = pc.get("lat"), pc.get("lng")
        council = geo.council_at(lat, lng) if lat and lng else None
        slug = lib["url"].rstrip("/").rsplit("/", 1)[-1]
        for ev in events:
            yield Item(
                source_id="events-libraries",
                external_id=f"{slug}|{ev['title']}|{ev['start'].isoformat()}",
                type="event",
                title=ev["title"],
                url=lib["url"],
                summary=ev["details"][:300],
                body=ev["details"],
                starts_at=to_iso(ev["start"]),
                ends_at=to_iso(ev["end"]),
                lat=lat,
                lng=lng,
                location_label=f"{lib['name']}, {lib['address']}" if lib["address"] else lib["name"],
                council_slug=council,
                no_geocode=bool(lat),
                extra={"organiser": "Libraries NI", "venue": lib["name"], "price": price_of(ev["details"])},
            )


register(Source("events-libraries", "Libraries NI", f"{BASE}/events/", "event", fetch, every_hours=24, group="events"))
