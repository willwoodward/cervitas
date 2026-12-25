"""Council and council-tourism "what's on" pages -> events.

Each listing page is harvested generically: every link to an event detail page that sits in a
small "card" containing a date becomes an event. Location text is matched to the gazetteer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urljoin, urlparse

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node

from .. import http
from ..items import Item, to_iso
from .base import Source, log, register
from .meetings import DATE_PATTERNS, find_date

LOCATION_RE = re.compile(
    r"(?:Location|Venue)\b\s*:?\s*(.{3,80}?)(?=\s{2,}|\s(?:When|Date|Time|More|Book|View|Openings|Season)\b|$)", re.I
)
AT_RE = re.compile(r"\bat\s+([A-Z][\w'’,-]*(?:\s[A-Z\d][\w'’,-]*){0,5})")
GENERIC = re.compile(
    r"^(openings?|season|location|venue|when|where|view|book( now)?|more info|see full details|read more|"
    r"details|free|family fun|concert|exhibition)\b",
    re.I,
)
TIME_RE = re.compile(r"(?<![£$€\d.,])\b(\d{1,2})[:.](\d{2})\s*(am|pm)?\b", re.I)  # not "£22.50"


def _all_dates(text: str) -> list[date]:
    out: list[date] = []
    for pat in DATE_PATTERNS[:2]:
        for m in pat.finditer(text):
            d = find_date(m.group(0))
            if d and d not in out:
                out.append(d)
    return sorted(out)


MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
YEARLESS = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")\b", re.I)


def _yearless_dates(text: str, href: str, today: date) -> list[date]:
    """ "Tue, 5 January - Tue, 23 March": the year comes from the link (/events/2027/january/...) or, failing
    that, is the next occurrence; an end date before its start runs into the next year."""
    year_hint = re.search(r"/(20\d\d)/", href)
    out: list[date] = []
    for m in YEARLESS.finditer(text):
        day, month = int(m.group(1)), MONTHS.index(m.group(2).lower()) + 1
        year = int(year_hint.group(1)) if year_hint and not out else (out[0].year if out else today.year)
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        if not out and not year_hint and d < today - timedelta(days=183):
            d = d.replace(year=d.year + 1)  # a start more than six months ago is next year's
        if out and d < out[0]:
            d = d.replace(year=d.year + 1)  # an end before its start runs into the next year
        if d not in out:
            out.append(d)
        if len(out) == 2:
            break
    return out


def price_of(text: str) -> str | None:
    """ "free" / "paid" when the card says so (a price, or "free" / "no charge"), else None."""
    if re.search(r"[£€]\s?\d", text):
        return "paid"
    if re.search(r"\b(free(?! parking)( entry| admission| event)?|no charge)\b", text, re.I):
        return "free"
    return None


def _card(a: Node) -> Node | None:
    node, depth = a.parent, 0
    while node is not None and depth < 6:
        txt = node.text(separator=" ", strip=True)
        if len(txt) > 700:
            return None
        if find_date(txt) or YEARLESS.search(txt):
            return node
        node, depth = node.parent, depth + 1
    return None


def harvest_events(
    page_url: str, *, council: str | None, source_id: str, path_hint: str | None = None, max_pages: int = 1
) -> list[Item]:
    host = urlparse(page_url).netloc
    today = datetime.now(UTC).date()
    items: dict[str, Item] = {}
    url = page_url
    for _ in range(max_pages):
        doc = HTMLParser(http.get(url).text)
        main = doc.css_first("main") or doc.css_first("#main-content") or doc.css_first("#content") or doc.body
        if main is None:
            break
        seen_cards: set[int] = set()
        for a in main.css("a[href]"):
            href = urljoin(url, a.attributes.get("href") or "")
            p = urlparse(href)
            if p.netloc != host or href.rstrip("/") == page_url.rstrip("/") or "#" in href:
                continue
            if path_hint and path_hint not in p.path:
                continue
            if href in items:
                continue
            card = _card(a)
            if card is None or card.mem_id in seen_cards:
                continue
            seen_cards.add(card.mem_id)
            text = card.text(separator="  ", strip=True)
            dates = _all_dates(text) or _yearless_dates(text, href, today)
            if not dates:
                continue
            start, end = dates[0], dates[-1] if len(dates) > 1 else None
            if (end or start) < today - timedelta(days=1) or start > today + timedelta(days=365):
                continue
            candidates = [n.text(separator=" ", strip=True) for n in card.css("h2, h3, h4, h5")]
            candidates += [x.text(separator=" ", strip=True) for x in card.css("a[href]")]
            title = next((t for t in candidates if len(t) >= 4 and not GENERIC.match(t) and not find_date(t)), "")
            if not title:
                continue
            when = datetime.combine(start, datetime.min.time(), tzinfo=UTC)
            tm = TIME_RE.search(text)
            if tm:
                hr = (
                    int(tm.group(1)) % 12 + (12 if (tm.group(3) or "").lower() == "pm" else 0)
                    if tm.group(3)
                    else int(tm.group(1))
                )
                if 0 <= hr < 24:
                    when = when.replace(hour=hr, minute=int(tm.group(2)))
            loc = LOCATION_RE.search(text)
            location = loc.group(1).strip(" ,-") if loc else None
            if not location:
                m = AT_RE.search(text)
                location = m.group(1).strip(" ,.") if m else None
            if location:
                location = re.split(r"\s*\n\s*", location)[0].strip(" ,.") or None
            if location and title.lower() == location.lower():
                continue
            desc = text
            for pat in DATE_PATTERNS:
                desc = pat.sub(" ", desc)
            desc = " ".join(desc.replace(title, " ").split())
            items[href] = Item(
                source_id=source_id,
                external_id=href,
                type="event",
                title=title,
                url=href,
                summary=desc[:300],
                body=text,
                starts_at=to_iso(when),
                ends_at=to_iso(datetime.combine(end, datetime.max.time().replace(microsecond=0), tzinfo=UTC))
                if end
                else None,
                location_label=location,
                council_slug=council,
                extra={"organiser": "council", "venue": location, "price": price_of(text)},
            )
        nxt = doc.css_first('a[rel="next"], .pagination a.next, a.next')
        if not nxt:
            break
        url = urljoin(url, nxt.attributes.get("href") or "")
    return list(items.values())


EVENT_PAGES = [
    # source id, publisher, url, council slug, path hint, pages
    (
        "events-derry-strabane",
        "Derry City and Strabane District Council",
        "https://www.derrystrabane.com/what-s-on/events-(sv)",
        "derry-strabane",
        "/what-s-on/events-(sv)/",
        3,
    ),
    (
        "events-causeway",
        "Visit Causeway Coast and Glens",
        "https://www.visitcausewaycoastandglens.com/whats-on",
        "causeway-coast-glens",
        None,
        2,
    ),
    (
        "events-mid-east-antrim",
        "Mid and East Antrim Borough Council",
        "https://www.midandeastantrim.gov.uk/article/1175/Events-calendar",
        "mid-east-antrim",
        None,
        2,
    ),
    (
        "events-armagh",
        "Visit Armagh",
        "https://visitarmagh.com/category/events/",
        "armagh-banbridge-craigavon",
        None,
        3,
    ),
    ("events-belfast", "Belfast City Council", "https://www.belfastcity.gov.uk/events", "belfast", None, 2),
    (
        "events-antrim-newtownabbey",
        "Antrim and Newtownabbey Borough Council",
        "https://antrimandnewtownabbey.gov.uk/events/",
        "antrim-newtownabbey",
        "/events/20",
        1,
    ),
    (
        "events-ards",
        "Visit Ards and North Down",
        "https://www.visitardsandnorthdown.com/whats-on",
        "ards-north-down",
        None,
        2,
    ),
    (
        "events-lisburn",
        "Visit Lisburn Castlereagh",
        "https://www.visitlisburncastlereagh.com/whats-on",
        "lisburn-castlereagh",
        None,
        2,
    ),
    (
        "events-fermanagh-omagh",
        "Fermanagh Lakelands",
        "https://www.fermanaghlakelands.com/whats-on",
        "fermanagh-omagh",
        None,
        2,
    ),
    ("events-mid-ulster", "Visit Mid Ulster", "https://www.visitmidulster.com/whats-on", "mid-ulster", None, 3),
    (
        "events-newry",
        "Visit Mourne Gullion Strangford",
        "https://www.visitmournegullionstrangford.com/whats-on",
        "newry-mourne-down",
        None,
        2,
    ),
]


def _events(source_id: str, url: str, council: str, hint: str | None, pages: int):
    def fetch() -> Iterable[Item]:
        try:
            yield from harvest_events(url, council=council, source_id=source_id, path_hint=hint, max_pages=pages)
        except Exception as e:
            log.info("events %s failed: %s", url, e)
            raise

    return fetch


for sid, name, url, council, hint, pages in EVENT_PAGES:
    # derrystrabane.com refuses some of GitHub's servers (403) but not others.
    blocked_sometimes = council == "derry-strabane"
    register(
        Source(
            sid,
            name,
            url,
            "event",
            _events(sid, url, council, hint, pages),
            every_hours=12,
            group="events",
            ci_blocked_sometimes=blocked_sometimes,
        )
    )
