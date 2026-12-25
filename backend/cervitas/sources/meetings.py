"""Council & committee meetings (agendas, minutes, audio) for the 11 councils.

Councils run several different systems:
  * ModernGov ......... Belfast
  * DecisionTime / CMIS (Fermanagh & Omagh, ABC, Mid Ulster): NOT used - their robots.txt
                        disallows automated access, so those councils need another route.
  * plain web pages ... the rest: harvested generically, by finding document links that sit
                        next to a date and a committee name.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from urllib.parse import unquote, urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node

from .. import http
from ..items import Item, to_iso
from .base import Source, log, register

_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
LOOKBACK_DAYS = 120
LOOKAHEAD_DAYS = 120


def _in_window(d: date) -> bool:
    today = datetime.now(UTC).date()
    return today - timedelta(days=LOOKBACK_DAYS) <= d <= today + timedelta(days=LOOKAHEAD_DAYS)


def _meeting(
    council: str,
    source_id: str,
    committee: str,
    when: datetime,
    url: str,
    *,
    location: str | None = None,
    agenda: str | None = None,
    minutes: str | None = None,
    audio: str | None = None,
    docs: list[dict] | None = None,
    ext: str | None = None,
) -> Item:
    committee = " ".join(committee.split()).strip(" -–,:")
    tm = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?\b", committee, re.I)
    if tm and not when.hour:
        h = (
            int(tm.group(1)) % 12 + (12 if (tm.group(3) or "").lower() == "pm" else 0)
            if tm.group(3)
            else int(tm.group(1))
        )
        if 0 <= h < 24:
            when = when.replace(hour=h, minute=int(tm.group(2)))
    committee = re.sub(r"\b\d{1,2}[:.]\d{2}\s*(am|pm)?\b", " ", committee, flags=re.I)
    committee = re.sub(rf"^(?:{_MONTHS})\b\s*", "", committee.strip(), flags=re.I)
    committee = re.sub(r"\bmeetings?\b", " ", committee, flags=re.I)
    committee = " ".join(committee.split()).strip(" -–,:") or "Council"
    if committee.lower() in ("council", "the council", "full council"):
        committee = "Full Council"
    is_council = bool(re.fullmatch(r"(the )?(full |monthly |special )?council", committee, re.I))
    title = f"{committee} meeting"
    return Item(
        source_id=source_id,
        external_id=ext or f"{committee}|{when.date().isoformat()}",
        type="council_meeting",
        title=title,
        url=url,
        summary=f"{committee} — {when.strftime('%A %-d %B %Y')}"
        + (f", {when.strftime('%-I.%M%p').lower()}" if when.hour else "")
        + (f" at {location}" if location else ""),
        starts_at=to_iso(when),
        council_slug=council,
        location_label=location,
        no_geocode=True,
        extra={
            "committee": committee,
            "full_council": is_council,
            "agenda_url": agenda,
            "minutes_url": minutes,
            "audio_url": audio,
            "documents": docs or [],
        },
    )


# --------------------------------------------------------------------------- ModernGov (Belfast)


def _moderngov(council: str, source_id: str, base: str):
    def fetch() -> Iterable[Item]:
        today = datetime.now(UTC).date()
        months = {(d.year, d.month) for d in (today + timedelta(days=30 * k) for k in range(-3, 4))}
        seen = set()
        for y, m in sorted(months):
            doc = HTMLParser(
                http.get(
                    f"{base}/mgCalendarMonthView.aspx", params={"M": m, "DD": y, "CID": 0, "OT": "", "C": -1, "MR": 0}
                ).text
            )
            for a in doc.css("a[title]"):
                t = a.attributes.get("title") or ""
                mt = re.match(r"Meeting of (.+), (\d{2}/\d{2}/\d{4})\s*(.*)$", t)
                if not mt:
                    continue
                committee, d, tm = mt.groups()
                when = datetime.strptime(d, "%d/%m/%Y").replace(tzinfo=UTC)
                tmm = re.match(r"(\d{1,2})\.(\d{2})\s*(am|pm)", tm.strip(), re.I)
                if tmm:
                    h = int(tmm.group(1)) % 12 + (12 if tmm.group(3).lower() == "pm" else 0)
                    when = when.replace(hour=h, minute=int(tmm.group(2)))
                href = urljoin(base + "/", a.attributes.get("href") or "")
                if href in seen:
                    continue
                seen.add(href)
                loc = None
                if a.parent and a.parent.text():
                    after = a.parent.text(strip=True).split(" - ", 1)
                    loc = after[1].strip() if len(after) > 1 else None
                yield _meeting(
                    council, source_id, committee, when, href, location=loc, agenda=href, ext=href.split("MId=")[-1]
                )

    return fetch


register(
    Source(
        "meetings-belfast",
        "Belfast City Council",
        "https://minutes.belfastcity.gov.uk/mgCalendarMonthView.aspx",
        "council_meeting",
        _moderngov("belfast", "meetings-belfast", "https://minutes.belfastcity.gov.uk"),
        every_hours=12,
        group="meetings",
    )
)


# --------------------------------------------------------------------------- Generic page harvester

DATE_PATTERNS = [
    re.compile(rf"(?<![A-Za-z0-9])(\d{{1,2}})(?:st|nd|rd|th)?[\s_-]+({_MONTHS})\.?,?[\s_-]+(20\d\d)(?!\d)", re.I),
    re.compile(rf"(?<![A-Za-z0-9])({_MONTHS})[\s_-]+(\d{{1,2}})(?:st|nd|rd|th)?,?[\s_-]+(20\d\d)(?!\d)", re.I),
    re.compile(r"(?<!\d)(\d{1,2})[./_-](\d{1,2})[./_-](20\d\d|\d\d)(?!\d)"),
    re.compile(r"(?<!\d)(20\d\d)[._-](\d{2})[._-](\d{2})(?!\d)"),
    re.compile(r"(?<!\d)(\d{2})(\d{2})(20\d\d)(?!\d)"),
]


def find_date(text: str) -> date | None:
    for i, pat in enumerate(DATE_PATTERNS):
        for m in pat.finditer(text or ""):
            try:
                if i == 0:
                    d = datetime.strptime(f"{m.group(1)} {m.group(2)[:3]} {m.group(3)}", "%d %b %Y")
                elif i == 1:
                    d = datetime.strptime(f"{m.group(2)} {m.group(1)[:3]} {m.group(3)}", "%d %b %Y")
                elif i == 2:
                    y = int(m.group(3))
                    d = datetime(y + 2000 if y < 100 else y, int(m.group(2)), int(m.group(1)))
                elif i == 3:
                    d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                else:
                    d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                return d.date()
            except ValueError:
                continue
    return None


DOC_RE = re.compile(r"\.(pdf|docx?|mp3|mp4|m4a)(\?|$)|agenda|minutes|audio|meeting[-_ ]pack|soundcloud|youtube", re.I)
BLOCK_TAGS = {"li", "tr", "article", "section", "details", "dl", "div", "p", "td"}


def _classify_doc(label: str, href: str) -> str:
    s = f"{label} {href}".lower()
    if "minute" in s:
        return "minutes"
    if any(k in s for k in ("audio", ".mp3", "soundcloud", "recording", "youtube", "webcast", ".mp4")):
        return "audio"
    return "agenda"


def _block_for(a: Node) -> Node | None:
    node = a.parent
    depth = 0
    while node is not None and depth < 6:
        if node.tag in BLOCK_TAGS:
            txt = node.text(separator=" ", strip=True)
            if len(txt) > 800:
                return None
            if find_date(txt):
                return node
        node = node.parent
        depth += 1
    return None


def harvest_meetings(
    council: str, source_id: str, page_url: str, *, committee: str | None = None, html: str | None = None
) -> list[Item]:
    doc = HTMLParser(html or http.get(page_url).text)
    main = doc.css_first("main") or doc.css_first("#main-content") or doc.css_first("#content") or doc.body
    if main is None:
        return []
    groups: dict[tuple, dict] = {}
    for a in main.css("a[href]"):
        href = unquote(a.attributes.get("href") or "")
        label = a.text(separator=" ", strip=True)
        if not DOC_RE.search(href + " " + label) or href.startswith(("#", "mailto:")):
            continue
        block = _block_for(a)
        context = block.text(separator=" ", strip=True) if block else label
        d = find_date(context) or find_date(href)
        if not d or not _in_window(d):
            continue
        name = committee
        if not name:
            # committee = block text minus link labels and the date
            txt = context
            for sub in block.css("a") if block else []:
                txt = txt.replace(sub.text(separator=" ", strip=True), " ")
            for pat in DATE_PATTERNS:
                txt = pat.sub(" ", txt)
            txt = re.sub(r"\((PDF|DOC)[^)]*\)|\b(View Details|Download|PDF|MB|KB|Meeting pack)\b", " ", txt, flags=re.I)
            txt = re.sub(r"\b(Mon|Tues?|Wed|Thu|Thurs|Fri|Sat|Sun)(day)?\b", " ", txt, flags=re.I)
            name = " ".join(txt.split()).strip(" -–,:|") or ""
            if not name or len(name) > 90:
                name = _committee_from_href(href) or "Council meeting"
        key = (name.lower(), d)
        g = groups.setdefault(key, {"name": name, "date": d, "docs": []})
        g["docs"].append(
            {
                "kind": _classify_doc(label, href),
                "title": label or _classify_doc(label, href).title(),
                "url": urljoin(page_url, href),
            }
        )
    out = []
    for g in groups.values():
        docs = g["docs"]
        first = {k: next((x["url"] for x in docs if x["kind"] == k), None) for k in ("agenda", "minutes", "audio")}
        when = datetime.combine(g["date"], datetime.min.time(), tzinfo=UTC)
        out.append(
            _meeting(
                council,
                source_id,
                g["name"],
                when,
                first["agenda"] or first["minutes"] or page_url,
                agenda=first["agenda"],
                minutes=first["minutes"],
                audio=first["audio"],
                docs=docs[:8],
            )
        )
    return out


def _committee_from_href(href: str) -> str | None:
    fn = re.sub(r"\.[a-z0-9]+(\?.*)?$", "", href.rsplit("/", 1)[-1])
    fn = re.sub(r"[-_]+", " ", fn)
    fn = re.sub(r"\b\d+\b|\b(agenda|minutes|pack|meeting|mins|redacted|final|v\d)\b", " ", fn, flags=re.I)
    fn = " ".join(fn.split())
    return fn.title() if 4 <= len(fn) <= 80 else None


# Per-council page lists for the generic harvester
GENERIC_PAGES: dict[str, tuple[str, str, list[tuple[str, str | None]]]] = {
    "meetings-ccg": (
        "causeway-coast-glens",
        "Causeway Coast and Glens Borough Council",
        [
            ("https://causewaycoastandglens.gov.uk/council/minutes", None),
        ],
    ),
    "meetings-mea": (
        "mid-east-antrim",
        "Mid and East Antrim Borough Council",
        [
            ("https://www.midandeastantrim.gov.uk/Committee-Meetings", None),
            ("https://www.midandeastantrim.gov.uk/Past-Meetings", None),
        ],
    ),
    "meetings-nmd": (
        "newry-mourne-down",
        "Newry, Mourne and Down District Council",
        [
            ("https://www.newrymournedown.org/council-committee-agenda-minutes-audio-council", "Council"),
            (
                "https://www.newrymournedown.org/council-committee-agenda-minutes-audio-active-and-healthy-communities-committee",
                "Active and Healthy Communities Committee",
            ),
            (
                "https://www.newrymournedown.org/council-committee-agenda-minutes-audio-economy-regeneration-tourism-committee",
                "Economy, Regeneration and Tourism Committee",
            ),
            (
                "https://www.newrymournedown.org/council-committee-agenda-minutes-audio-strategy-policy-and-resources-committee",
                "Strategy, Policy and Resources Committee",
            ),
            (
                "https://www.newrymournedown.org/council-committee-agenda-minutes-audio-planning-committee",
                "Planning Committee",
            ),
            (
                "https://www.newrymournedown.org/council-committee-agenda-minutes-audio-audit-committee",
                "Audit Committee",
            ),
            (
                "https://www.newrymournedown.org/council-committee-agenda-minutes-audio-special-council",
                "Special Council",
            ),
        ],
    ),
}


def _generic(source_id: str, council: str, pages: list[tuple[str, str | None]]):
    def fetch() -> Iterable[Item]:
        for url, committee in pages:
            try:
                yield from harvest_meetings(council, source_id, url, committee=committee)
            except Exception as e:
                log.info("meeting page %s failed: %s", url, e)

    return fetch


for sid, (slug, name, pages) in GENERIC_PAGES.items():
    register(
        Source(sid, name, pages[0][0], "council_meeting", _generic(sid, slug, pages), every_hours=12, group="meetings")
    )


# --------------------------------------------------------------------------- Ards and North Down (year pages)


def _ards() -> Iterable[Item]:
    base = "https://www.ardsandnorthdown.gov.uk"
    doc = HTMLParser(http.get(f"{base}/council/Committee-and-Council-Meetings").text)
    years = {
        str(datetime.now(UTC).year),
        str((datetime.now(UTC) + timedelta(days=LOOKAHEAD_DAYS)).year),
        str((datetime.now(UTC) - timedelta(days=LOOKBACK_DAYS)).year),
    }
    # Each committee is a heading followed by links to its year pages
    pages: list[tuple[str, str | None]] = []
    for a in doc.css("a[href]"):
        if a.text(strip=True) in years:
            href = urljoin(base, a.attributes.get("href") or "")
            heading = None
            node = a.parent
            for _ in range(4):
                if node is None:
                    break
                h = node.css_first("h2, h3, h4")
                if h:
                    heading = h.text(strip=True)
                    break
                node = node.parent
            pages.append((href, heading))
    for url, committee in dict.fromkeys(pages):
        try:
            page = HTMLParser(http.get(url).text)
            title = page.css_first("h1")
            name = committee or (title.text(strip=True).rsplit(" ", 1)[0] if title else None)
            yield from harvest_meetings("ards-north-down", "meetings-ards", url, committee=name, html=page.html)
        except Exception as e:
            log.info("ards page %s failed: %s", url, e)


register(
    Source(
        "meetings-ards",
        "Ards and North Down Borough Council",
        "https://www.ardsandnorthdown.gov.uk/council/Committee-and-Council-Meetings",
        "council_meeting",
        _ards,
        every_hours=24,
        group="meetings",
    )
)


# --------------------------------------------------------------------------- Published schedules (ABC, Lisburn)

SCHEDULE_WHEN = re.compile(
    rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTHS})\s+(20\d\d)(?:\D{{0,12}}?(\d{{1,2}})[:.](\d{{2}})\s*(am|pm))?",
    re.I,
)


def _when(text: str) -> datetime | None:
    m = SCHEDULE_WHEN.search(text)
    if not m:
        return None
    d = find_date(m.group(0))
    if not d:
        return None
    when = datetime.combine(d, datetime.min.time(), tzinfo=UTC)
    if m.group(4):
        h = int(m.group(4)) % 12 + (12 if m.group(6).lower() == "pm" else 0)
        when = when.replace(hour=h, minute=int(m.group(5)))
    return when


def parse_schedule(html: str, council: str, source_id: str, url: str) -> list[Item]:
    """A council's published list of upcoming meetings: table rows (committee | date | time), or a heading per
    committee followed by a list of dates. No per-meeting pages, so each links to the schedule."""
    doc = HTMLParser(html)
    main = doc.css_first("main") or doc.css_first("#main-content") or doc.css_first("#content") or doc.body
    out: dict[str, Item] = {}
    if main is None:
        return []

    def add(committee: str, text: str) -> None:
        when = _when(text)
        if not when or not _in_window(when.date()):
            return
        special = (
            " (special meeting)" if re.search(r"\bspecial\b", text, re.I) and "special" not in committee.lower() else ""
        )
        item = _meeting(council, source_id, committee + special, when, url, ext=f"{committee}|{when.isoformat()}")
        out[item.external_id] = item

    for row in main.css("tr"):
        cells = [c.text(separator=" ", strip=True) for c in row.css("td")]
        if len(cells) >= 2 and not SCHEDULE_WHEN.search(cells[0]):
            add(cells[0], " ".join(cells[1:]))
    for h in main.css("h2, h3, h4"):
        name = h.text(strip=True)
        nxt = h.next
        while nxt is not None and nxt.tag in ("-text", "br"):
            nxt = nxt.next
        if nxt is not None and nxt.tag in ("ul", "ol") and name:
            for li in nxt.css("li"):
                add(name, li.text(separator=" ", strip=True))
    return list(out.values())


SCHEDULES = {
    "meetings-abc": (
        "armagh-banbridge-craigavon",
        "Armagh City, Banbridge and Craigavon Borough Council",
        "https://www.armaghbanbridgecraigavon.gov.uk/council/schedule-of-meetings/",
    ),
    "meetings-lisburn": (
        "lisburn-castlereagh",
        "Lisburn and Castlereagh City Council",
        "https://www.lisburncastlereagh.gov.uk/council-and-performance/meetings-and-minutes/scheduled-meetings?delta=60",
    ),
}


def _schedule(source_id: str, council: str, url: str):
    def fetch() -> Iterable[Item]:
        return parse_schedule(http.get(url).text, council, source_id, url.split("?")[0])

    return fetch


for sid, (slug, name, url) in SCHEDULES.items():
    register(Source(sid, name, url, "council_meeting", _schedule(sid, slug, url), every_hours=24, group="meetings"))

register(
    Source(
        "meetings-derry",
        "Derry City and Strabane District Council",
        "https://meetings.derrycityandstrabanedistrict.com/mgCalendarMonthView.aspx",
        "council_meeting",
        _moderngov("derry-strabane", "meetings-derry", "https://meetings.derrycityandstrabanedistrict.com"),
        every_hours=12,
        group="meetings",
        ci_reachable=False,  # times out from GitHub's servers (25 Dec 2026); fine from a home connection
    )
)
