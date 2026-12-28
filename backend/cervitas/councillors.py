"""Councillors for every council that publishes them on a page we're allowed to read.

Each council lists its councillors differently, but the pages share a shape: a heading per district
electoral area (DEA), then for each person a "Councillor/Alderman Name" line followed by party, phone
and email lines. One line-based parser, given the council's DEA names, reads them all; a few councils
need a tweak (names written "Surname, First", or the DEA on a "District: X" line).

Belfast and Derry & Strabane use ModernGov, read by `_moderngov`.
Derry & Strabane's site times out from GitHub's servers, so the scheduled update falls back on a copy of its
list in seeds/ (refresh it from a home connection: see `seed_path`).
Not covered: Mid Ulster (its councillor system's robots.txt disallows everything), and anything a site
blocks (we never work around a block).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote, urljoin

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
            if name.lower().startswith(("search", "information", "allowances", "attendance", "code of conduct")):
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


_NOT_A_PHOTO = re.compile(
    r"logo|icon|sprite|banner|footer|social|facebook|twitter|/general/|placeholder|\.svg|\.gif", re.I
)


# Some councils (Antrim and Newtownabbey) show each photo as a CSS background, not an <img>.
_BG_URL = re.compile(r"""background(?:-image)?\s*:[^;]*?url\(\s*(?:'([^']+)'|"([^"]+)"|([^'")\s]+))\s*\)""", re.I)


def photos_for(html: str, base: str, names: list[str]) -> dict[str, str]:
    """Match the photos on a councillor listing to the people on it. For each person, in order of trust:
    the photo's alt text names them; its file name contains their name; or it's the last photo before
    their name on the page (with no other councillor's name in between). Returns name -> absolute URL."""
    doc = HTMLParser(html)
    for sel in ("script", "style", "noscript", "header", "footer", "nav"):
        for n in doc.css(sel):
            n.decompose()
    root = doc.css_first("main") or doc.css_first("#content") or doc.body
    if root is None:
        return {}
    by_norm = {_norm(n): n for n in names}
    words = {n: [w for w in re.findall(r"[a-z]+", _norm_words(n)) if len(w) > 1] for n in names}
    surnames = {n: (words[n][-1] if words[n] else "") for n in names}
    common = {sn for sn in surnames.values() if list(surnames.values()).count(sn) > 1}
    out: dict[str, str] = {}
    used: set[str] = set()
    seq: list[tuple[str, str, str]] = []  # (kind, value, alt) in page order: ("img", url, alt) / ("text", text, "")
    for node in root.traverse(include_text=True):
        bg = _BG_URL.search(node.attributes.get("style") or "") if node.tag not in ("img", "-text") else None
        if node.tag == "img" or bg:
            a = node.attributes
            src = (
                (bg.group(1) or bg.group(2) or bg.group(3))
                if bg
                else a.get("data-fallback-src") or a.get("src") or a.get("data-src") or ""
            )
            if not src or src.startswith("data:") or _NOT_A_PHOTO.search(src):
                continue
            url = urljoin(base, src.replace(" ", "%20"))
            if seq and seq[-1][0] == "img" and seq[-1][1] == url:
                continue  # responsive images: the same photo twice in a row
            seq.append(("img", url, a.get("alt") or ""))
        elif node.tag == "-text":
            t = " ".join((node.text_content or "").split())
            if t:
                seq.append(("text", t, ""))

    def give(name: str, url: str) -> None:
        if name not in out and url not in used:
            out[name] = url
            used.add(url)

    def who(text: str) -> str | None:
        t = _norm_words(text)
        for n in names:
            w = words[n]
            if len(w) >= 2 and w[0] in t.split() and w[-1] in t.split():
                return n
            if _norm(text) == _norm(n):
                return n
        return by_norm.get(_norm(text))

    imgs = [(u, alt) for k, u, alt in seq if k == "img"]
    for u, alt in imgs:  # 1. alt text
        n = who(alt) if alt else None
        if n:
            give(n, u)
    for u, _ in imgs:  # 2. file name
        # The whole path: some sites keep the name in a folder ("/image/1079/Robert-Adair/fallback.jpg").
        f = _norm_words(unquote(u.split("://", 1)[-1].split("/", 1)[-1].split("?")[0]).replace("+", " "))
        fw = set(re.findall(r"[a-z]+", f))
        hits = [
            n
            for n in names
            if surnames[n]
            and surnames[n] in fw
            and (len(words[n]) < 2 or words[n][0] in fw or surnames[n] not in common)
        ]
        # Several fit ("Armstrong-Cotter" also contains "Armstrong"): take the one with the most words in it.
        score = {n: sum(w in fw for w in words[n]) for n in hits}
        best = [n for n in hits if score[n] == max(score.values(), default=0)]
        if len(best) == 1:
            give(best[0], u)
    last: str | None = None  # 3. position
    for kind, val, _ in seq:
        if kind == "img":
            last = val
        else:
            n = who(val)
            if n:
                if last and last not in used:
                    give(n, last)
                last = None
    return out


def _norm_words(s: str) -> str:
    """Lower-case words with accents and punctuation folded, for matching names."""
    import unicodedata

    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z]+", s.lower().replace("'", "")))


def _listing(urls: list[str], *, surname_first: bool = False) -> Callable[[str], list[dict]]:
    def fetch(slug: str) -> list[dict]:
        deas = geo.deas_for_council(slug)
        people: list[dict] = []
        for u in urls:
            html = http.get(u).text
            found = parse_lines(_lines(html), deas, surname_first=surname_first)
            photos = photos_for(html, u, [p["name"] for p in found])
            for p in found:
                people.append(
                    _person(p["name"], "Councillor", p["party"], photo=photos.get(p["name"]), url=u, area=p["area"])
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
    photos = photos_for(html, base, [p["name"] for p in people.values()])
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
        _person(p["name"], "Councillor", p["party"], photo=photos.get(p["name"]), url=url, area=p["area"])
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


SEEDS = Path(__file__).parent / "seeds"


def seed_path(slug: str) -> Path:
    """A committed copy of a council's list, for councils the scheduled update can't reach. To refresh it,
    run `cervitas reps` from a home connection, then copy `reps:councillors:<slug>` from the cache here."""
    return SEEDS / f"councillors-{slug}.json"


def refresh(db_set: Callable[[str, object], None], db_get: Callable[[str], object] | None = None) -> dict[str, int]:
    """Fetch every council's councillors. A council that fails keeps its previous list; with no previous
    list, it starts from its seed copy, where there is one."""
    counts: dict[str, int] = {}
    for slug, fetch in SOURCES.items():
        key = f"reps:councillors:{slug}"
        try:
            people = fetch(slug)
        except Exception as e:
            log.warning("councillors for %s failed: %s", slug, e)
            people = []
        if len(people) >= 10:  # a real council has 40-60; fewer means the page changed
            db_set(key, people)
            counts[slug] = len(people)
            continue
        log.warning("councillors for %s: only %d found, keeping the old list", slug, len(people))
        seed = seed_path(slug)
        if db_get is not None and not db_get(key) and seed.exists():
            people = json.loads(seed.read_text(encoding="utf-8"))
            db_set(key, people)
            counts[slug] = len(people)
            log.info("councillors for %s: no list yet, using the seed copy (%d)", slug, len(people))
    return counts
