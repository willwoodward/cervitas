"""Councillors for every council that publishes them on a page we're allowed to read.

Each council lists its councillors differently, but the pages share a shape: a heading per district
electoral area (DEA), then for each person a "Councillor/Alderman Name" line followed by party, phone
and email lines. One line-based parser, given the council's DEA names, reads them all; a few councils
need a tweak (names written "Surname, First", or the DEA on a "District: X" line).

Belfast and Derry & Strabane use ModernGov, read by `_moderngov`.
Not covered: Mid Ulster (its councillor system's robots.txt disallows everything), and anything a site
blocks (we never work around a block).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from . import geo, http
from .representatives import _person

log = logging.getLogger("cervitas.councillors")

PARTIES = {
    "apni": "Alliance",
    "alliance": "Alliance",
    "alliance party": "Alliance",
    "sf": "Sinn Féin",
    "sinn fein": "Sinn Féin",
    "sinn féin": "Sinn Féin",
    "dup": "DUP",
    "democratic unionist party": "DUP",
    "uup": "UUP",
    "ulster unionist party": "UUP",
    "sdlp": "SDLP",
    "tuv": "TUV",
    "traditional unionist voice": "TUV",
    "green": "Green Party",
    "green party": "Green Party",
    "pbp": "People Before Profit",
    "people before profit": "People Before Profit",
    "pup": "PUP",
    "progressive unionist party": "PUP",
    "aontú": "Aontú",
    "aontu": "Aontú",
    "independent": "Independent",
    "independent unionist": "Independent Unionist",
    "independent nationalist": "Independent",
    "other": None,
}
TITLE = re.compile(r"^(?:the\s+)?(?:right worshipful\s+)?(councillor|alderman|cllr\.?|ald\.?)\s+(.+)$", re.I)
PHONE = re.compile(r"(?:\+44\s?|0)(?:7\d{3}|28)\s?\d{2,4}\s?\d{3,4}(?:\s?\d{2,4})?")
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
ROLE = re.compile(r",?\s*\(?(deputy\s+)?(lord\s+)?(mayor|chair(?:person)?|vice[- ]chair|high sheriff)\)?\s*$", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def party_name(s: str | None) -> str | None:
    if not s:
        return None
    k = s.strip().lower().rstrip(".")
    if k in PARTIES:
        return PARTIES[k]
    for key, v in PARTIES.items():
        if v and len(key) > 4 and key in k:
            return v
    return None


def _lines(html: str) -> list[str]:
    # Put email addresses from mailto links into the text, then flatten the main content to lines.
    html = re.sub(r"<a[^>]*href=\"mailto:([^\"?]+)[^\"]*\"[^>]*>.*?</a>", r" \1 ", html, flags=re.S | re.I)
    doc = HTMLParser(html)
    for sel in ("script", "style", "nav", "header", "footer", "noscript"):
        for n in doc.css(sel):
            n.decompose()
    root = doc.css_first("main") or doc.css_first("#content") or doc.body
    text = root.text(separator="\n") if root else ""
    out: list[str] = []
    for raw in text.split("\n"):
        line = " ".join(raw.replace("\xa0", " ").split())
        if not line:
            continue
        # Emails split over two lines ("samantha.burns@" + "lisburncastlereagh.gov.uk").
        if out and out[-1].endswith("@"):
            out[-1] += line
            continue
        out.append(line)
    return out


def _clean_name(s: str) -> str:
    s = re.sub(r"\s*\(ex[- ]officio\)", "", s, flags=re.I)
    s = ROLE.sub("", s).strip(" ,")
    s = re.sub(r"\s+(BEM|MBE|OBE|MLA)$", "", s)
    return " ".join(s.split())


def parse_lines(lines: list[str], deas: list[str], *, surname_first: bool = False, headings: bool = True) -> list[dict]:
    """People from a councillor listing. `deas` are the council's DEA names, used to spot headings
    ("Airport DEA Councillors", "Crotlieve Councillors", "Enniskillen") and "District: X" lines.
    `headings=False` for listings with no DEA headings, where a bare town name is just an address."""
    by_norm = {_norm(d): d for d in deas}

    def dea_in(line: str) -> str | None:
        t = re.sub(r"\b(dea|councillors|elected members|district electoral area|district)\b:?", " ", line, flags=re.I)
        return by_norm.get(_norm(t))

    people: list[dict] = []
    cur_dea: str | None = None
    cur: dict | None = None
    start = -1  # line where the current person began
    skip = False
    for i, line in enumerate(lines):
        if skip:
            skip = False
            continue
        m = TITLE.match(line)
        name = None
        if re.fullmatch(r"(councillor|alderman|cllr\.?)", line, re.I) and i + 1 < len(lines) and len(lines[i + 1]) < 50:
            name, skip = _clean_name(lines[i + 1]), True  # title and name on separate lines (ABC)
        elif m and len(line) < 70 and not line.lower().startswith(("councillor search", "councillors ")):
            name = _clean_name(m.group(2))
            if name.lower().startswith(("search", "information", "allowances", "attendance")):
                name = None
        elif surname_first and i + 1 < len(lines) and lines[i + 1].lower().startswith("party"):
            sm = re.match(r"^([^,]{2,30}),\s*(.{2,40})$", line)
            if sm:
                name = _clean_name(f"{sm.group(2)} {sm.group(1)}")
            elif re.fullmatch(r"[A-Z][\w'’-]+(?: [A-Z][\w'’-]+){1,3}", line):
                name = _clean_name(line)  # the odd entry written "First Surname"
        if name and (cur is None or cur["name"] != name):
            cur = {"name": name, "party": None, "area": cur_dea, "phone": None, "email": None}
            people.append(cur)
            start = i
            continue
        if line.lower().startswith("district:") or line.lower().startswith("dea:"):
            d = dea_in(line.split(":", 1)[1])
            if d and cur:
                cur["area"] = d
            continue
        d = None if line.endswith(",") else dea_in(line)  # "Antrim," is an address line
        if d:
            # A DEA line just after a name and party belongs to that person (Causeway); otherwise
            # it's a heading for the people that follow.
            if cur and cur["party"] and i - start <= 3:
                cur["area"] = d
            elif headings:
                cur_dea = d
                cur = None
            continue
        if cur is None:
            continue
        if cur["party"] is None:
            p = party_name(line.split(":", 1)[1] if line.lower().startswith("party:") else line)
            if p:
                cur["party"] = p
                continue
        if cur["email"] is None:
            em = EMAIL.search(line)
            if em:
                cur["email"] = em.group(0).rstrip(".")
                continue
        if cur["phone"] is None:
            ph = PHONE.search(line.replace("-", " "))
            if ph:
                cur["phone"] = " ".join(ph.group(0).split())
    # one entry per person
    seen: dict[str, dict] = {}
    for p in people:
        k = _norm(p["name"])
        if k in seen:
            for f in ("party", "area", "phone", "email"):
                seen[k][f] = seen[k][f] or p[f]
        else:
            seen[k] = p
    return list(seen.values())


def _moderngov(base: str, slug: str) -> list[dict]:
    """ModernGov member index: each entry lists name, DEA and party."""
    doc = HTMLParser(http.get(f"{base}/mgMemberIndex.aspx?bcr=1").text)
    out = []
    for li in doc.css(".mgThumbsList li"):
        parts = [p.strip() for p in li.text(separator="|", strip=True).split("|") if p.strip()]
        if len(parts) < 2:
            continue
        name = re.sub(
            r"^(The )?(Rt Hon )?((Deputy )?(Lord )?Mayor|High Sheriff)?,?\s*(Councillor|Alderman)\s+", "", parts[0]
        )
        a = li.css_first("a[href]")
        img = li.css_first("img")
        src = img.attributes.get("src") if img else None
        out.append(
            _person(
                _clean_name(name),
                "Councillor",
                party_name(parts[-1]) or (parts[-1] if len(parts) >= 3 else None),
                photo=(base + "/" + src.lstrip("/")) if src else None,
                url=(base + "/" + (a.attributes.get("href") or "").lstrip("/")) if a else None,
                area=parts[1],
            )
            | {"council_slug": slug}
        )
    return out


def _listing(urls: list[str], *, surname_first: bool = False) -> Callable[[str], list[dict]]:
    def fetch(slug: str) -> list[dict]:
        deas = geo.deas_for_council(slug)
        people: list[dict] = []
        for u in urls:
            for p in parse_lines(_lines(http.get(u).text), deas, surname_first=surname_first):
                people.append(
                    _person(p["name"], "Councillor", p["party"], url=u, area=p["area"])
                    | {"council_slug": slug, "phone": p["phone"], "email": p["email"]}
                )
        return people

    return fetch


def _ards(slug: str) -> list[dict]:
    """Ards and North Down's councillor search lists names and phones; its Area and Party filter
    links (one page each) say who is in which DEA and party."""
    base = "https://www.ardsandnorthdown.gov.uk"
    url = f"{base}/article/1631/Councillor-Search"
    html = http.get(url).text
    deas = geo.deas_for_council(slug)
    people = {_norm(p["name"]): p for p in parse_lines(_lines(html), deas, headings=False)}
    for p in people.values():
        p["area"] = None
    doc = HTMLParser(html)
    for a in doc.css("a.facet__link"):
        t = a.css_first(".facet__title")
        title = t.text(strip=True) if t else ""
        dea = next((d for d in deas if _norm(d) == _norm(title)), None)
        party = None if dea else party_name(title)
        if not (dea or party):
            continue
        href = a.attributes.get("href") or ""
        for q in parse_lines(
            _lines(http.get(base + href if href.startswith("/") else href).text), deas, headings=False
        ):
            p = people.get(_norm(q["name"]))
            if p and dea:
                p["area"] = dea
            elif p and party:
                p["party"] = party
    return [
        _person(p["name"], "Councillor", p["party"], url=url, area=p["area"])
        | {"council_slug": slug, "phone": p["phone"], "email": p["email"]}
        for p in people.values()
    ]


MEA = "https://www.midandeastantrim.gov.uk/article"
SOURCES: dict[str, Callable[[str], list[dict]]] = {
    "antrim-newtownabbey": _listing(["https://antrimandnewtownabbey.gov.uk/councillors/"]),
    "ards-north-down": _ards,
    "armagh-banbridge-craigavon": _listing(
        [
            "https://www.armaghbanbridgecraigavon.gov.uk/councillors",
            "https://www.armaghbanbridgecraigavon.gov.uk/councillors/page/2/",
            "https://www.armaghbanbridgecraigavon.gov.uk/councillors/page/3/",
        ]
    ),
    "belfast": lambda slug: _moderngov("https://minutes.belfastcity.gov.uk", slug),
    "causeway-coast-glens": _listing(["https://causewaycoastandglens.gov.uk/council/councillors"]),
    "derry-strabane": lambda slug: _moderngov("https://meetings.derrycityandstrabanedistrict.com", slug),
    "fermanagh-omagh": _listing(["https://www.fermanaghomagh.com/your-council/councillors/"]),
    "lisburn-castlereagh": _listing(
        ["https://www.lisburncastlereagh.gov.uk/council-and-performance/councillors-and-committees"]
    ),
    "mid-east-antrim": _listing(
        [
            f"{MEA}/1235/Ballymena-elected-members",
            f"{MEA}/1236/Bannside-elected-members",
            f"{MEA}/1237/Braid-elected-members",
            f"{MEA}/1238/Carrick-Castle-elected-members",
            f"{MEA}/1239/Coast-Road-elected-members",
            f"{MEA}/1240/Knockagh-elected-members",
            f"{MEA}/1241/Larne-Lough-elected-members",
        ]
    ),
    "newry-mourne-down": _listing(["https://www.newrymournedown.org/your-councillors"], surname_first=True),
}


def refresh(db_set: Callable[[str, object], None]) -> dict[str, int]:
    """Fetch every council's councillors. A council that fails keeps its previous list."""
    counts: dict[str, int] = {}
    for slug, fetch in SOURCES.items():
        try:
            people = fetch(slug)
        except Exception as e:
            log.warning("councillors for %s failed: %s", slug, e)
            continue
        if len(people) >= 10:  # a real council has 40-60; fewer means the page changed
            db_set(f"reps:councillors:{slug}", people)
            counts[slug] = len(people)
        else:
            log.warning("councillors for %s: only %d found, keeping the old list", slug, len(people))
    return counts
