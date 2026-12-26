"""Bin collection days, estimated per area from each council's own bin-day lookup.

How it stays polite:
- Rounds are contiguous, so we sample a coarse grid (about 2 km) over each council, look up one address at
  the postcode nearest each grid point, and only add points between neighbours that disagree (down to about
  250 m). Expect a few thousand lookups across NI for the first pass, spread over weeks.
- Each daily run does a small budget (CERVITAS_BIN_BUDGET, default 40 lookups), towns first, then re-checks
  points older than 60 days. One lookup = 1 to 4 requests to the council, paced by cervitas.http.

What we store is a pattern per bin (weekday, every N weeks, a known date), plus the dates the council
listed (so holiday changes show). The browser works out the next dates for the nearest sampled point.

Councils: 8 of 11. Belfast's lookup is disallowed by robots.txt; Causeway and Derry & Strabane publish
calendars but no address lookup. Newry, Mourne and Down's schedules are images, so we keep the weekday only.
"""

from __future__ import annotations

import html as htmllib
import json
import logging
import os
import re
import statistics
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from itertools import pairwise

from . import db, geo, http

log = logging.getLogger("cervitas.bins")

BUDGET = int(os.getenv("CERVITAS_BIN_BUDGET", "40"))
REFRESH_DAYS = 60
DLAT, DLNG = 0.02, 0.032  # level-0 grid, about 2.2 km each way at NI latitudes
LAT0, LNG0 = 54.0, -8.2
MAX_LEVEL = 3  # 2.2 km / 8, about 280 m

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = {
    m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])
}
NOT_HOMES = re.compile(
    r"\b(LEISURE|CHURCH|SCHOOL|COLLEGE|LTD|LIMITED|UNIT|CENTRE|HALL|SURGERY|CLUB|OFFICE|HOTEL|BAR|"
    r"SHOP|STORE|GARAGE|PHARMACY|CHAPEL|MEETING HOUSE|HOSPITAL|PRACTICE|PLC|TRUST|SITE|PLOT|WORKS)\b",
    re.I,
)


@dataclass
class Bin:
    name: str
    kind: str  # general | recycling | garden | glass | food | all
    colour: str
    weekday: int | None = None  # 0 = Monday
    every: int | None = None  # weeks
    anchor: str | None = None  # a collection date on the regular weekday (ISO)
    dates: list[str] = field(default_factory=list)  # the council's listed dates (ISO), holiday changes included
    url: str | None = None  # the round's own calendar, where the council publishes one (Newry, Mourne & Down)


# --------------------------------------------------------------------------- shared helpers


def _text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def kind_of(name: str) -> tuple[str, str]:
    """(kind, colour) from a bin's name as the council writes it."""
    n = name.lower()
    if "glass" in n:
        return "glass", "#0E7490"
    if any(w in n for w in ("brown", "garden", "organic", "food", "green /", "green/")):
        return ("food", "#65A30D") if n.strip() == "food" else ("garden", "#8B5A2B")
    if any(w in n for w in ("blue", "recycl", "wheelie box", "kerbside")):
        return "recycling", "#2563EB"
    if any(w in n for w in ("grey", "gray")):
        return "general", "#6B7280"
    if any(w in n for w in ("black", "residual", "refuse", "general", "landfill", "domestic")):
        return "general", "#27272A"
    return "general", "#52525B"


def tidy_name(name: str) -> str:
    n = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.strip())  # "ResidualBin" -> "Residual Bin"
    n = re.sub(r"\s*/\s*", "/", re.sub(r"\s+", " ", n))
    n = {"Domestic": "General waste", "Residual Bin": "General waste bin", "Recycle Bin": "Recycling bin"}.get(n, n)
    return n[:1].upper() + n[1:].lower() if n.isupper() or n.istitle() else n


def year_for(day: int, month: int, today: date) -> date:
    """A day and month with no year: the one closest to today (calendars span the new year)."""
    options = []
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            options.append(date(y, month, day))
        except ValueError:
            continue
    return min(options, key=lambda d: abs((d - today).days))


def infer(by_bin: dict[str, list[date]], defaults: dict[str, int] | None = None) -> list[Bin]:
    """Patterns from listed dates. The weekday is the most common one (holiday weeks shift a day); the
    frequency is the typical gap; bins with one date use the council's stated frequency, if known."""
    out = []
    for name, ds in by_bin.items():
        ds = sorted(set(ds))
        if not ds:
            continue
        kind, colour = kind_of(name)
        counts = Counter(d.weekday() for d in ds)
        top = max(counts.values())
        weekday = next(d.weekday() for d in reversed(ds) if counts[d.weekday()] == top)
        regular = [d for d in ds if d.weekday() == weekday]
        gaps = [round((b - a).days / 7) for a, b in pairwise(regular)]
        gaps = [g for g in gaps if g >= 1]
        every = round(statistics.median(gaps)) if gaps else (defaults or {}).get(kind)
        out.append(
            Bin(tidy_name(name), kind, colour, weekday, every, regular[-1].isoformat(), [d.isoformat() for d in ds])
        )
    return sorted(out, key=lambda b: (b.anchor or "", b.name))


def signature(bins: list[Bin]) -> str:
    """Two places share a round if this matches: kinds, weekdays and which week of the cycle."""
    parts = []
    for b in bins:
        phase = ""
        if b.every and b.anchor:
            phase = str((date.fromisoformat(b.anchor).toordinal() // 7) % b.every)
        parts.append(f"{b.kind}:{b.weekday}:{b.every}:{phase}")
    return "|".join(sorted(set(parts)))


def _homes(addresses: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """(id, address) pairs that look like homes, falling back to all of them."""
    homes = [a for a in addresses if not NOT_HOMES.search(a[1])]
    return homes or addresses


# --------------------------------------------------------------------------- parsers (offline-testable)

AZURE_LINE = re.compile(
    r" : (Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2}) ([A-Z][a-z]{2})"
    r" then every (?:(alternate|second|third|fourth) )?(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
)
EVERY = {None: 1, "alternate": 2, "second": 2, "third": 3, "fourth": 4}


def parse_azure(calendar_html: str, today: date) -> list[Bin]:
    """Ards and North Down / Mid Ulster: "Grey Bin : Thu 31 Dec then every alternate Thu"."""
    text = _text(calendar_html).split(" Key:")[0]
    out, prev = [], 0
    for m in AZURE_LINE.finditer(text):
        # The name is whatever sits between the previous entry and this one, minus any
        # "X : No live X container for this address(Fri)" entries in between.
        name = re.split(r"\(\w{3}\)", text[prev : m.start()])[-1].strip()
        prev = m.end()
        if not name or name.lower() == "trade":
            continue
        d = year_for(int(m.group(2)), MONTHS[m.group(3).lower()], today)
        kind, colour = kind_of(name)
        out.append(Bin(tidy_name(name), kind, colour, d.weekday(), EVERY[m.group(4)], d.isoformat(), [d.isoformat()]))
    return sorted(out, key=lambda b: (b.anchor or "", b.name))


def parse_isl(view_html: str, today: date) -> list[Bin]:
    """Lisburn & Castlereagh / Fermanagh & Omagh (ISL Fusion): a month grid, one cell per day."""
    by: dict[str, list[date]] = {}
    for cell in re.findall(r"(?s)<td[^>]*>(.*?)</td>", view_html):
        t = re.search(r'<abbr title="\w+ (\d{1,2})\w* (\w+)(?: (\d{4}))?"', cell)
        if not t or t.group(2).lower()[:3] not in MONTHS:
            continue
        day, month = int(t.group(1)), MONTHS[t.group(2).lower()[:3]]
        d = date(int(t.group(3)), month, day) if t.group(3) else year_for(day, month, today)
        for name in re.findall(r'<img[^>]*alt="([^"]+)"', cell):
            by.setdefault(name, []).append(d)
    return infer(by)


def parse_abc(result_html: str) -> list[Bin]:
    """Armagh, Banbridge & Craigavon: "Domestic Collections --> Saturday 02/01/2027 --> Friday 15/01/2027"."""
    text = _text(result_html)
    by: dict[str, list[date]] = {}
    for m in re.finditer(r"([A-Z][A-Za-z &]+?) Collections((?: --> \w+day \d\d/\d\d/\d{4})+)", text):
        ds = [datetime.strptime(x, "%d/%m/%Y").date() for x in re.findall(r"\d\d/\d\d/\d{4}", m.group(2))]
        by[m.group(1).replace("&", "and")] = ds
    return infer(by)


AN_DEFAULTS = {"general": 2, "garden": 2, "recycling": 1}  # its FAQ: black and brown fortnightly, boxes weekly


def parse_an(schedule_html: str) -> list[Bin]:
    """Antrim & Newtownabbey: "Mon 28 Dec, 2026 Wheelie boxes Thu 7 Jan, 2027 Black bins Brown bins"."""
    text = _text(schedule_html)
    text = text[text.find("Bins Schedule") :] if "Bins Schedule" in text else text
    text = text.split("View More Collection Dates")[0]
    by: dict[str, list[date]] = {}
    parts = re.split(r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2} [A-Z][a-z]{2}, \d{4})", text)
    for when, what in zip(parts[1::2], parts[2::2], strict=False):
        d = datetime.strptime(when, "%d %b, %Y").date()
        for name in re.findall(r"([A-Z][a-z]+ (?:bins?|boxe?s?))\b", what):
            by.setdefault(name, []).append(d)
    return infer(by, AN_DEFAULTS)


def parse_whitespace(schedule_html: str) -> list[Bin]:
    """Mid & East Antrim (Whitespace): "26/12/2026 Refuse Black Bin 02/01/2027 Organic Brown Bin"."""
    text = _text(schedule_html)
    by: dict[str, list[date]] = {}
    for when, name in re.findall(r"(\d\d/\d\d/\d{4}) ((?:[A-Z][a-z]+ ){0,3}(?:Bin|Box|Caddy))", text):
        by.setdefault(name, []).append(datetime.strptime(when, "%d/%m/%Y").date())
    return infer(by)


def parse_nmd(search_html: str) -> tuple[list[Bin], str | None]:
    """Newry, Mourne & Down: addresses link to a round's PDF calendar, e.g. MON-Z1.pdf. Weekday only."""
    rounds = Counter(re.findall(r'href="(https?://[^"]*/bin-collections/([A-Z]{3})-[^"/]+\.pdf)[^"]*"', search_html))
    if not rounds:
        return [], None
    (url, day), _ = rounds.most_common(1)[0]
    if day.title() not in DAYS:
        return [], url
    pdf = url.split("?")[0]
    return [Bin("Bin collection day", "all", "#27272A", DAYS.index(day.title()), url=pdf)], pdf


# --------------------------------------------------------------------------- lookups (network)


def _azure(base: str) -> Callable[[str], list[Bin] | None]:
    def lookup(pc: str) -> list[Bin] | None:
        a = http.get_json(f"{base}/api/addresses/{pc.replace(' ', '')}")
        addrs = _homes([(x["uprn"], x["addressText"]) for x in a.get("addresses") or []])
        for uprn, _ in addrs[:2]:  # the first may be a flat with no bins of its own
            bins = parse_azure(http.get_json(f"{base}/api/calendarhtml/{uprn}")["calendarHTML"], date.today())
            if bins:
                return bins
        return [] if addrs else None

    return lookup


def _isl(base: str) -> Callable[[str], list[Bin] | None]:
    def lookup(pc: str) -> list[Bin] | None:
        h = http.get(f"{base}/address/{pc.replace(' ', '%20')}").json().get("html", "")
        addrs = _homes(re.findall(r'href="/view/([^/"]+)/">([^<]+)<', h))
        if not addrs:
            return None
        return parse_isl(http.get(f"{base}/view/{addrs[0][0]}/").text, date.today())

    return lookup


def _abc(pc: str) -> list[Bin] | None:
    base = "https://www.armaghbanbridgecraigavon.gov.uk/resident"
    h = http.get(f"{base}/binday-address/", params={"postcode": pc}).text
    addrs = _homes([(v, t.strip()) for v, t in re.findall(r'<option value="(\d+)">([^<]+)</option>', h)])
    if not addrs:
        return None
    return parse_abc(http.get(f"{base}/binday-result/", params={"address": addrs[0][0]}).text)


def _form_fields(page: str) -> dict[str, str]:
    out = {}
    for tag in re.findall(r"<input[^>]*>", page):
        name, value = re.search(r'name="([^"]+)"', tag), re.search(r'value="([^"]*)"', tag)
        kind = re.search(r'type="([^"]+)"', tag)
        if name and (not kind or kind.group(1) in ("hidden", "text")):
            out[htmllib.unescape(name.group(1))] = htmllib.unescape(value.group(1)) if value else ""
    return out


def _an(pc: str) -> list[Bin] | None:
    url = "https://antrimandnewtownabbey.gov.uk/binchecker/"
    p = "p$lt$ctl07$pageplaceholder$p$lt$ctl02$BinCollectionLookup$"
    f = _form_fields(http.get(url).text)
    f.update({p + "txtBinSearch": pc, p + "btnBinSearch": "Go"})
    h = http.post(url, data=f).text
    addrs = _homes([(v, t.strip()) for v, t in re.findall(r'<option[^>]*value="(\d+)"[^>]*>([^<]+)<', h)])
    if not addrs:
        return None
    return parse_an(http.get(url, params={"Id": addrs[0][0]}).text)


def _mea(pc: str) -> list[Bin] | None:
    base = "https://nimea-wrp.whitespacews.com/"
    start = re.search(r'href="([^"]*serviceID=A&(?:amp;)?seq=1)"', http.get(base).text)
    if not start:
        raise RuntimeError("Whitespace: 'View my collections' link not found")
    form = http.get(htmllib.unescape(start.group(1))).text
    action = re.search(r'<form[^>]*action="([^"]*)"', form)
    if not action:
        raise RuntimeError("Whitespace: postcode form not found")
    data = {"address_name_number": "", "address_street": "", "street_town": "", "address_postcode": pc}
    h = http.post(htmllib.unescape(action.group(1)), data=data).text
    links = [
        (htmllib.unescape(u), _text(t))
        for u, t in re.findall(r'<a[^>]*href="([^"]*seq=3[^"]*)"[^>]*>(.*?)</a>', h, re.S)
    ]
    addrs = _homes(links)
    if not addrs:
        return None
    u = addrs[0][0]
    return parse_whitespace(http.get(u if u.startswith("http") else base + u.lstrip("/")).text)


def _nmd(pc: str) -> list[Bin] | None:
    out, sector = pc.split()
    url = "https://www.newrymournedown.org/weekly-bin-collection-and-calendar"
    h = http.post(url, data={"PostcodeBT": out, "PostcodeEND": sector, "postback": "1", "submit_btn": "Search"}).text
    bins, pdf = parse_nmd(h)
    if not bins:
        return None
    bins[0].url = pdf
    return bins


LOOKUPS: dict[str, Callable[[str], list[Bin] | None]] = {
    "ards-north-down": _azure("https://ardsandnorthdownbincalendar.azurewebsites.net"),
    "mid-ulster": _azure("https://midulsterbincalendar.azurewebsites.net"),
    "lisburn-castlereagh": _isl("https://lisburn.isl-fusion.com"),
    "fermanagh-omagh": _isl("https://fermanaghomagh.isl-fusion.com"),
    "armagh-banbridge-craigavon": _abc,
    "antrim-newtownabbey": _an,
    "mid-east-antrim": _mea,
    "newry-mourne-down": _nmd,
}
UNSUPPORTED = {
    "belfast": "Belfast's bin-day lookup is disallowed by robots.txt",
    "causeway-coast-glens": "Causeway publishes area calendars but no address lookup",
    "derry-strabane": "Derry & Strabane publishes one calendar but no address lookup",
}


def lookup(council: str, postcode: str) -> list[Bin] | None:
    """Bins for one postcode (first home-looking address). None if the council doesn't know the postcode."""
    return LOOKUPS[council](geo.normalise_postcode(postcode))


# --------------------------------------------------------------------------- sampling


def spacing(level: int) -> tuple[float, float]:
    return DLAT / 2**level, DLNG / 2**level


def point_id(council: str, level: int, lat: float, lng: float) -> tuple[str, float, float]:
    """Snap to the level's grid. Returns (id, lat, lng)."""
    dlat, dlng = spacing(level)
    i, j = round((lat - LAT0) / dlat), round((lng - LNG0) / dlng)
    return f"{council}:{level}:{i}:{j}", LAT0 + i * dlat, LNG0 + j * dlng


def seed() -> int:
    """Level-0 grid over every supported council (once). Points near towns get looked up first."""
    have = db.query("SELECT 1 FROM bin_points LIMIT 1")
    if have:
        return 0
    places = geo.place_centres()
    rows = []
    for i in range(0, 90):
        for j in range(0, 110):
            lat, lng = LAT0 + i * DLAT, LNG0 + j * DLNG
            council = geo.council_at(lat, lng)
            if council not in LOOKUPS:
                continue
            near = min((geo.haversine_km(lat, lng, p[1], p[2]) for p in places), default=99)
            pid, lat, lng = point_id(council, 0, lat, lng)
            rows.append((pid, council, 0, lat, lng, round(near, 2)))
    with db.tx() as c:
        c.executemany(
            "INSERT OR IGNORE INTO bin_points(id, council, level, lat, lng, priority) VALUES(?,?,?,?,?,?)", rows
        )
    return len(rows)


def nearest_postcode(lat: float, lng: float) -> str | None:
    r = http.get_json("https://api.postcodes.io/postcodes", params={"lon": lng, "lat": lat, "radius": 1000, "limit": 1})
    res = r.get("result") or []
    return res[0]["postcode"] if res else None


def nearest_postcodes(points: list[dict]) -> dict[int, str]:
    """Nearest postcode for many grid points at once: postcodes.io takes up to 100 per request, so a whole
    day's slice is one or two requests instead of one each (which would queue the parallel lookups)."""
    out: dict[int, str] = {}
    for i in range(0, len(points), 100):
        chunk = points[i : i + 100]
        body = {
            "geolocations": [{"longitude": p["lng"], "latitude": p["lat"], "radius": 1000, "limit": 1} for p in chunk]
        }
        try:
            res = http.request("POST", "https://api.postcodes.io/postcodes", json=body).json().get("result") or []
        except Exception as e:  # fall back to one at a time in sample_one
            log.warning("bulk postcode lookup failed: %s", e)
            continue
        for p, r in zip(chunk, res, strict=False):
            found = (r or {}).get("result") or []
            if found:
                out[p["id"]] = found[0]["postcode"]
    return out


def _densify(row: dict, sig: str) -> int:
    """Add a point between this one and any nearby sampled neighbour on a different round."""
    dlat, dlng = spacing(row["level"])
    near = db.query(
        "SELECT lat, lng, level, sig FROM bin_points WHERE council=? AND status='done' AND id<>? "
        "AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?",
        (
            row["council"],
            row["id"],
            row["lat"] - dlat * 1.5,
            row["lat"] + dlat * 1.5,
            row["lng"] - dlng * 1.5,
            row["lng"] + dlng * 1.5,
        ),
    )
    added = 0
    for n in near:
        level = max(row["level"], n["level"]) + 1
        if n["sig"] == sig or level > MAX_LEVEL:
            continue
        pid, lat, lng = point_id(row["council"], level, (row["lat"] + n["lat"]) / 2, (row["lng"] + n["lng"]) / 2)
        if geo.council_at(lat, lng) != row["council"]:
            continue
        with db.tx() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO bin_points(id, council, level, lat, lng, priority) VALUES(?,?,?,?,?,?)",
                (pid, row["council"], level, lat, lng, -1),  # boundaries before new ground
            )
            added += cur.rowcount
    return added


def sample_one(row: dict, pc_hint: str | None = None) -> str:
    """Look up one grid point. Returns its new status. `pc_hint`: its nearest postcode, if already known."""
    status, pc, bins, err = "none", row.get("postcode"), None, None
    try:
        pc = pc or pc_hint or nearest_postcode(row["lat"], row["lng"])
        if pc:
            same = db.query("SELECT bins, sig FROM bin_points WHERE postcode=? AND status='done' LIMIT 1", (pc,))
            if same and not row.get("postcode"):
                bins, status = same[0]["bins"], "done"  # another point already looked this postcode up
            else:
                found = lookup(row["council"], pc)
                if found:
                    bins, status = json.dumps([asdict(b) for b in found]), "done"
                elif found == []:
                    status = "empty"
    except http.Disallowed as e:
        status, err = "blocked", str(e)
    except Exception as e:  # one bad lookup must never stop the run
        status, err = "failed", f"{type(e).__name__}: {e}"[:300]
    sig = signature([Bin(**b) for b in json.loads(bins)]) if bins else None
    with db.tx() as c:
        c.execute(
            "UPDATE bin_points SET postcode=?, status=?, bins=?, sig=?, error=?, checked_at=? WHERE id=?",
            (pc, status, bins, sig, err, db.now_iso(), row["id"]),
        )
    if sig:
        _densify(row, sig)
    return status


def run(budget: int | None = None) -> dict:
    """One polite slice of the sampling pass: new points first (boundaries, then towns), then stale ones."""
    seeded = seed()
    budget = BUDGET if budget is None else budget
    http.MIN_INTERVAL = max(http.MIN_INTERVAL, 2.0)  # at least 2 s between requests to one council
    stale = (datetime.now().astimezone() - timedelta(days=REFRESH_DAYS)).isoformat()
    rows = db.query(
        "SELECT * FROM bin_points WHERE status='pending' OR (status='failed' AND checked_at < ?) "
        "OR (status='done' AND checked_at < ?) "
        "ORDER BY status<>'pending', priority, level DESC, id LIMIT ?",
        ((datetime.now().astimezone() - timedelta(days=3)).isoformat(), stale, budget * 3),
    )
    # Round-robin across councils so no one site gets the whole budget.
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["council"], []).append(dict(r))
    order: list[dict] = []
    while any(by.values()) and len(order) < budget:
        for k in list(by):
            if by[k] and len(order) < budget:
                order.append(by[k].pop(0))
    # Councils run side by side, each working through its own list one lookup at a time: every council's
    # site sees exactly the traffic it did before (2 s apart at least), the run just doesn't wait in line.
    hints = nearest_postcodes([r for r in order if not r.get("postcode")])
    lists: dict[str, list[dict]] = {}
    for r in order:
        lists.setdefault(r["council"], []).append(r)

    def council_slice(rs: list[dict]) -> Counter:
        return Counter(sample_one(r, hints.get(r["id"])) for r in rs)

    counts: Counter = Counter()
    with ThreadPoolExecutor(max_workers=max(1, len(lists))) as ex:
        for c in ex.map(council_slice, lists.values()):
            counts += c
    left = db.query("SELECT COUNT(*) n FROM bin_points WHERE status='pending'")[0]["n"]
    return {"seeded": seeded, "looked_up": len(order), **counts, "pending": left}


# --------------------------------------------------------------------------- export


def export(council: str) -> dict:
    """What the browser needs: distinct patterns, and sampled points [lat, lng, pattern index, postcode]."""
    rows = db.query(
        "SELECT lat, lng, postcode, bins, sig FROM bin_points WHERE council=? AND status='done' ORDER BY id", (council,)
    )
    patterns: list[list[dict]] = []
    index: dict[str, int] = {}
    points = []
    for r in rows:
        if r["sig"] not in index:
            index[r["sig"]] = len(patterns)
            patterns.append(json.loads(r["bins"]))
        points.append([round(r["lat"], 5), round(r["lng"], 5), index[r["sig"]], r["postcode"]])
    return {
        "council": council,
        "supported": council in LOOKUPS,
        "note": UNSUPPORTED.get(council),
        "patterns": patterns,
        "points": points,
    }


def coverage() -> list[dict]:
    return [
        dict(r)
        for r in db.query(
            "SELECT council, status, COUNT(*) n FROM bin_points GROUP BY council, status ORDER BY council, status"
        )
    ]
