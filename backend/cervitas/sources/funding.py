"""Funding opportunities for NI people and organisations.

* GOV.UK Find a Grant: structured, filtered to schemes open in Northern Ireland
* The National Lottery Community Fund: programmes open in Northern Ireland
* Community Foundation NI, Arts Council NI and council grant pages: harvested programme cards
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urljoin, urlparse

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .. import http
from ..items import Item, clean_text, to_iso
from .base import Source, log, register
from .meetings import find_date

_MONEY = re.compile(r"£\s?([\d,]+(?:\.\d+)?)\s*(k|m|million)?", re.I)


def parse_amounts(text: str) -> tuple[int | None, int | None]:
    vals = []
    for m in _MONEY.finditer(text or ""):
        v = float(m.group(1).replace(",", ""))
        mult = (m.group(2) or "").lower()
        v *= 1_000 if mult == "k" else 1_000_000 if mult in ("m", "million") else 1
        vals.append(int(v))
    if not vals:
        return None, None
    if re.search(r"up to|maximum|max\.?", text or "", re.I) and len(vals) == 1:
        return None, vals[0]
    return (min(vals), max(vals)) if len(vals) > 1 else (vals[0], vals[0])


ELIGIBILITY = {
    "individual": r"individual|personal|artist|student|resident",
    "community_group": r"community (group|organisation)|constituted group|voluntary group|residents.? association|community-led",
    "charity": r"charit|non-profit|not-for-profit|vcse|voluntary (and|&) community|social enterprise",
    "business": r"business|private sector|sme|enterprise|company|companies|start-?up",
    "farm": r"farm|agricultur|landowner|land manager|forestry|fisher",
    "public_body": r"public sector|public bod|council|school",
}


def eligibility(text: str) -> list[str]:
    return [k for k, pat in ELIGIBILITY.items() if re.search(pat, text or "", re.I)]


def _deadline(text: str) -> str | None:
    m = re.search(r"(clos\w*|deadline|apply by|submit\w* by|until)[^.]{0,60}", text or "", re.I)
    d = find_date(m.group(0)) if m else None
    return to_iso(d.isoformat()) if d else None


def _funding_item(
    source_id: str,
    funder: str,
    title: str,
    url: str,
    text: str,
    *,
    council: str | None = None,
    closes: str | None = None,
    opens: str | None = None,
    extra: dict | None = None,
) -> Item:
    lo, hi = parse_amounts(text)
    ex = {"funder": funder, "amount_min": lo, "amount_max": hi, "eligibility": eligibility(text), "body_name": funder}
    ex.update(extra or {})
    return Item(
        source_id=source_id,
        external_id=url,
        type="funding",
        title=title,
        url=url,
        summary=text,
        closes_at=closes or _deadline(text),
        starts_at=opens,
        council_slug=council,
        no_geocode=True,
        extra=ex,
    )


# --------------------------------------------------------------------------- GOV.UK Find a Grant

FAG = "https://www.find-government-grants.service.gov.uk"


def _find_a_grant() -> Iterable[Item]:
    seen = set()
    for page in range(1, 60):
        doc = HTMLParser(http.get(f"{FAG}/grants", params={"page": page}).text)
        lis = doc.css("ul.grants_list > li")
        if not lis:
            break
        for li in lis:
            a = li.css_first("h2 a")
            if not a:
                continue
            url = urljoin(FAG, a.attributes.get("href") or "")
            if url in seen:
                continue
            seen.add(url)
            rows = {}
            for row in li.css(".govuk-summary-list__row"):
                dt, dd = row.css_first("dt"), row.css_first("dd")
                if dt and dd:
                    rows[dt.text(strip=True).lower()] = dd.text(separator=" ", strip=True)
            loc = rows.get("location", "")
            if not re.search(r"northern ireland|national|uk-wide|united kingdom", loc, re.I):
                continue
            p_el = li.css_first("p")
            desc = p_el.text(strip=True) if p_el else ""
            text = f"{desc} {rows.get('how much you can get', '')}"
            lo, hi = parse_amounts(rows.get("how much you can get", ""))
            yield _funding_item(
                "find-a-grant",
                rows.get("funding organisation", "UK Government"),
                a.text(strip=True),
                url,
                desc,
                closes=to_iso(rows.get("closing date")),
                opens=to_iso(rows.get("opening date")),
                extra={
                    "amount_min": lo,
                    "amount_max": hi,
                    "location": loc,
                    "eligibility": eligibility(rows.get("who can apply", "") + " " + text),
                    "who_can_apply": rows.get("who can apply"),
                },
            )


register(
    Source(
        "find-a-grant",
        "GOV.UK Find a Grant",
        f"{FAG}/grants",
        "funding",
        _find_a_grant,
        every_hours=24,
        group="funding",
    )
)


# --------------------------------------------------------------------------- Generic programme cards

SKIP_HEADINGS = re.compile(
    r"^(contact|related|share|useful links|more information|search|filter|menu|cookies?|"
    r"follow us|news|latest|quick links|on this page|in this section|footer)",
    re.I,
)


def harvest_programmes(
    page_url: str, *, min_text: int = 30, require: str | None = None, link_within: str | None = None
) -> list[tuple[str, str, str]]:
    """(title, url, text) for each heading-with-link block on a funding page."""
    doc = HTMLParser(http.get(page_url).text)
    main = doc.css_first("main") or doc.css_first("#main-content") or doc.css_first("#content") or doc.body
    if main is None:
        return []
    host = urlparse(page_url).netloc
    out, seen = [], set()
    for h in main.css("h2, h3, h4"):
        title = h.text(separator=" ", strip=True)
        if len(title) < 5 or SKIP_HEADINGS.match(title):
            continue
        a = h.css_first("a[href]")
        block = h.parent
        if a is None and block is not None:
            a = block.css_first("a[href]")
        if a is None:
            continue
        href = urljoin(page_url, a.attributes.get("href") or "")
        if href.startswith(("mailto:", "tel:")) or href.rstrip("/") == page_url.rstrip("/") or href in seen:
            continue
        if link_within and link_within not in href:
            continue
        text = block.text(separator=" ", strip=True) if block is not None else title
        if len(text) > 1500:
            text = title
        text = text.replace(title, "", 1).strip() or title
        if len(text) < min_text and urlparse(href).netloc != host:
            continue
        if require and not re.search(require, f"{title} {text}", re.I):
            continue
        seen.add(href)
        out.append((title, href, text))
    return out


def _programmes(
    source_id: str,
    funder: str,
    pages: list[str],
    *,
    council: str | None = None,
    require: str | None = None,
    link_within: str | None = None,
):
    def fetch() -> Iterable[Item]:
        for page in pages:
            try:
                for title, url, text in harvest_programmes(page, require=require, link_within=link_within):
                    yield _funding_item(source_id, funder, title, url, clean_text(text), council=council)
            except Exception as e:
                log.info("funding page %s failed: %s", page, e)

    return fetch


PROGRAMME_SOURCES = [
    # id, funder, pages, council, require-regex, link-must-contain
    (
        "tnlcf",
        "The National Lottery Community Fund",
        ["https://www.tnlcommunityfund.org.uk/funding/funding-programmes?locations=northern_ireland"],
        None,
        r"northern ireland|across the uk|uk-wide|all of the uk",
        "/funding/funding-programmes/",
    ),
    (
        "cfni",
        "Community Foundation NI",
        ["https://communityfoundationni.org/achieving-impact/available-grants/"],
        None,
        None,
        None,
    ),
]

for sid, funder, pages, council, require, within in PROGRAMME_SOURCES:
    register(
        Source(
            sid,
            funder,
            pages[0],
            "funding",
            _programmes(sid, funder, pages, council=council, require=require, link_within=within),
            every_hours=24,
            group="funding",
        )
    )


# --------------------------------------------------------------------------- Curated portals
# Funders whose schemes live behind their own portals or unstructured pages. Listed as
# always-open "where to look" entries; descriptions are deliberately generic (no invented
# amounts or deadlines).

PORTALS = [
    (
        "Arts Council of Northern Ireland funding",
        "Arts Council of Northern Ireland",
        "https://artscouncil-ni.org/funding",
        "Funding for arts organisations and individual artists across Northern Ireland.",
        None,
        ["individual", "charity"],
    ),
    (
        "Funding ABC community grants",
        "Armagh City, Banbridge and Craigavon Borough Council",
        "https://www.armaghbanbridgecraigavon.gov.uk/fundingabc/",
        "The council's community grants programme, with a funding hub and newsletter.",
        "armagh-banbridge-craigavon",
        ["community_group", "charity"],
    ),
    (
        "Council grant aid",
        "Fermanagh and Omagh District Council",
        "https://www.fermanaghomagh.com/services/sponsorship-grants-bursaries/grant-aid/",
        "Grant aid programmes for community and voluntary groups in Fermanagh and Omagh.",
        "fermanagh-omagh",
        ["community_group", "charity"],
    ),
    (
        "Council grants and funding",
        "Causeway Coast and Glens Borough Council",
        "https://causewaycoastandglens.gov.uk/grantsandfunding",
        "Grants and funding offered by Causeway Coast and Glens Borough Council.",
        "causeway-coast-glens",
        ["community_group", "charity", "business"],
    ),
    (
        "Business grants and funding",
        "Newry, Mourne and Down District Council",
        "https://www.newrymournedown.org/business-grants-and-funding",
        "Business and community grant schemes from Newry, Mourne and Down District Council.",
        "newry-mourne-down",
        ["business", "community_group"],
    ),
    (
        "Funding and grants",
        "Derry City and Strabane District Council",
        "https://www.derrystrabane.com/business/business-support/funding-grants",
        "Funding and grants from Derry City and Strabane District Council.",
        "derry-strabane",
        ["business", "community_group"],
    ),
    (
        "Halifax Foundation for Northern Ireland",
        "Halifax Foundation for Northern Ireland",
        "https://www.halifaxfoundationni.org/",
        "Grants for registered charities working in Northern Ireland.",
        None,
        ["charity"],
    ),
    (
        "Ulster Garden Villages",
        "Ulster Garden Villages",
        "https://www.ulstergardenvillages.co.uk/",
        "Grants for charitable organisations in Northern Ireland.",
        None,
        ["charity"],
    ),
    (
        "DAERA grants and funding",
        "Department of Agriculture, Environment and Rural Affairs",
        "https://www.daera-ni.gov.uk/topics/grants-and-funding",
        "Grants and schemes for farmers, rural communities and environmental projects.",
        None,
        ["farm", "community_group"],
    ),
]


def _portals() -> Iterable[Item]:
    for title, funder, url, desc, council, elig in PORTALS:
        it = _funding_item(
            "funding-portals", funder, title, url, desc, council=council, extra={"kind": "portal", "eligibility": elig}
        )
        it.status_raw = "open"
        yield it


register(
    Source(
        "funding-portals",
        "Cervitas directory of NI funders",
        "",
        "funding",
        _portals,
        every_hours=24 * 7,
        group="funding",
    )
)
