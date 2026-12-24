"""The 11 NI councils (Local Government Districts) and the ways sources name them."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Council:
    slug: str
    name: str  # official name
    short: str  # name as used by OSNI / postcodes.io
    website: str
    psni_area: int  # PSNI news "Area" filter id (policing districts == councils)
    planning_prefix: str | None  # NI planning portal reference prefix, e.g. LA02
    aliases: tuple[str, ...] = field(default_factory=tuple)


COUNCILS: list[Council] = [
    Council(
        "antrim-newtownabbey",
        "Antrim and Newtownabbey Borough Council",
        "Antrim and Newtownabbey",
        "https://antrimandnewtownabbey.gov.uk",
        6,
        "LA03",
        ("antrim", "newtownabbey"),
    ),
    Council(
        "ards-north-down",
        "Ards and North Down Borough Council",
        "Ards and North Down",
        "https://www.ardsandnorthdown.gov.uk",
        7,
        "LA06",
        ("ards", "north down"),
    ),
    Council(
        "armagh-banbridge-craigavon",
        "Armagh City, Banbridge and Craigavon Borough Council",
        "Armagh City, Banbridge and Craigavon",
        "https://www.armaghbanbridgecraigavon.gov.uk",
        8,
        "LA08",
        ("armagh", "banbridge", "craigavon", "abc"),
    ),
    Council(
        "belfast", "Belfast City Council", "Belfast", "https://www.belfastcity.gov.uk", 9, "LA04", ("belfast city",)
    ),
    Council(
        "causeway-coast-glens",
        "Causeway Coast and Glens Borough Council",
        "Causeway Coast and Glens",
        "https://www.causewaycoastandglens.gov.uk",
        10,
        "LA01",
        ("causeway", "coleraine", "ballymoney", "limavady", "moyle"),
    ),
    Council(
        "derry-strabane",
        "Derry City and Strabane District Council",
        "Derry City and Strabane",
        "https://www.derrystrabane.com",
        11,
        "LA11",
        ("derry", "londonderry", "strabane"),
    ),
    Council(
        "fermanagh-omagh",
        "Fermanagh and Omagh District Council",
        "Fermanagh and Omagh",
        "https://www.fermanaghomagh.com",
        12,
        "LA10",
        ("fermanagh", "omagh", "enniskillen"),
    ),
    Council(
        "lisburn-castlereagh",
        "Lisburn and Castlereagh City Council",
        "Lisburn and Castlereagh",
        "https://www.lisburncastlereagh.gov.uk",
        13,
        "LA05",
        ("lisburn", "castlereagh"),
    ),
    Council(
        "mid-east-antrim",
        "Mid and East Antrim Borough Council",
        "Mid and East Antrim",
        "https://www.midandeastantrim.gov.uk",
        14,
        "LA02",
        ("ballymena", "larne", "carrickfergus"),
    ),
    Council(
        "mid-ulster",
        "Mid Ulster District Council",
        "Mid Ulster",
        "https://www.midulstercouncil.org",
        15,
        "LA09",
        ("magherafelt", "cookstown", "dungannon"),
    ),
    Council(
        "newry-mourne-down",
        "Newry, Mourne and Down District Council",
        "Newry, Mourne and Down",
        "https://www.newrymournedown.org",
        16,
        "LA07",
        ("newry", "mourne", "down", "downpatrick"),
    ),
]

BY_SLUG = {c.slug: c for c in COUNCILS}
BY_PLANNING_PREFIX = {c.planning_prefix: c for c in COUNCILS if c.planning_prefix}
BY_PSNI = {c.psni_area: c for c in COUNCILS}


def _norm(s: str) -> str:
    s = s.lower().replace("&", "and")
    s = re.sub(r"\b(borough|district|city|council)\b", " ", s)
    s = re.sub(r"[^a-z ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_NORM_NAMES = {_norm(c.short): c for c in COUNCILS} | {_norm(c.name): c for c in COUNCILS}


def match(name: str | None) -> Council | None:
    """Map any reasonable spelling of a council name to the Council."""
    if not name:
        return None
    n = _norm(name)
    if n in _NORM_NAMES:
        return _NORM_NAMES[n]
    # Exact-name containment, longest first ("mid and east antrim" before "antrim")
    for key in sorted(_NORM_NAMES, key=len, reverse=True):
        if key and key in n:
            return _NORM_NAMES[key]
    return None


def as_ref(slug: str | None) -> dict | None:
    if not slug or slug not in BY_SLUG:
        return None
    c = BY_SLUG[slug]
    return {"slug": c.slug, "name": c.short}
