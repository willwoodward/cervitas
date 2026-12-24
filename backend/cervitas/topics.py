"""Topic tags. A fast keyword classifier is always applied; the LLM pass can refine it."""

from __future__ import annotations

import re

TOPICS: dict[str, tuple[str, list[str]]] = {
    # slug: (label, keywords)
    "transport": (
        "Transport & roads",
        [
            "road",
            "roads",
            "traffic",
            "parking",
            "bus",
            "rail",
            "translink",
            "cycl",
            "footway",
            "pedestrian",
            "speed limit",
            "transport",
            "vehicle",
            "e-scooter",
            "taxi",
            "driving",
            "motorway",
            "greenway",
        ],
    ),
    "planning": (
        "Planning & development",
        [
            "planning",
            "development plan",
            "dwelling",
            "extension",
            "planning permission",
            "listed building",
            "conservation area",
            "local development",
        ],
    ),
    "housing": (
        "Housing",
        [
            "housing",
            "homeless",
            "tenant",
            "landlord",
            "nihe",
            "housing executive",
            "social housing",
            "private rented",
            "homes",
        ],
    ),
    "health": (
        "Health & social care",
        [
            "health",
            "hospital",
            "gp ",
            "nursing",
            "care home",
            "social care",
            "hsc",
            "mental health",
            "patient",
            "trust",
            "pharmac",
            "dental",
            "medicine",
        ],
    ),
    "education": (
        "Schools & education",
        [
            "school",
            "education",
            "pupil",
            "teacher",
            "university",
            "college",
            "curriculum",
            "skills",
            "early years",
            "childcare",
            "special educational",
        ],
    ),
    "farming": (
        "Farming & rural",
        [
            "farm",
            "agricultur",
            "rural",
            "livestock",
            "dairy",
            "cattle",
            "sheep",
            "daera",
            "fisher",
            "forestry",
            "crop",
            "slurry",
            "ammonia",
            "bovine",
            "tb ",
        ],
    ),
    "environment": (
        "Environment & climate",
        [
            "environment",
            "climate",
            "net zero",
            "carbon",
            "emission",
            "waste",
            "recycl",
            "pollution",
            "biodiversity",
            "water quality",
            "lough neagh",
            "flood",
            "nature",
            "air quality",
            "litter",
            "bin",
        ],
    ),
    "justice": (
        "Justice & policing",
        [
            "justice",
            "police",
            "policing",
            "crime",
            "court",
            "prison",
            "sentenc",
            "victim",
            "offend",
            "legal aid",
            "psni",
            "community safety",
        ],
    ),
    "economy": (
        "Jobs & economy",
        [
            "economy",
            "business",
            "employ",
            "jobs",
            "invest",
            "trade",
            "tourism",
            "retail",
            "enterprise",
            "minimum wage",
            "skills",
        ],
    ),
    "welfare": (
        "Benefits & support",
        [
            "benefit",
            "welfare",
            "universal credit",
            "pension",
            "poverty",
            "disab",
            "carer",
            "social security",
            "cost of living",
            "fuel",
        ],
    ),
    "community": (
        "Community & voluntary",
        [
            "community",
            "voluntary",
            "charity",
            "volunteer",
            "good relations",
            "church",
            "faith",
            "neighbourhood",
            "village",
            "residents",
        ],
    ),
    "culture": (
        "Arts, culture & sport",
        [
            "arts",
            "culture",
            "heritage",
            "museum",
            "library",
            "sport",
            "leisure",
            "festival",
            "music",
            "irish language",
            "ulster-scots",
            "ulster scots",
        ],
    ),
    "equality": (
        "Equality & rights",
        ["equality", "human rights", "discriminat", "gender", "race", "lgbt", "section 75", "inclusion", "accessib"],
    ),
    "finance": ("Public money & tax", ["budget", "rates", "tax", "finance", "spending", "fees", "charges", "revenue"]),
    "energy": (
        "Energy & utilities",
        [
            "energy",
            "electric",
            "gas ",
            "renewable",
            "wind farm",
            "solar",
            "heating",
            "water",
            "sewer",
            "ni water",
            "utility",
        ],
    ),
    "governance": (
        "Government & democracy",
        [
            "assembly",
            "executive",
            "council",
            "election",
            "governance",
            "minister",
            "legislation",
            "bill",
            "committee",
            "democra",
            "ethics",
        ],
    ),
    "children": ("Children & families", ["child", "young people", "youth", "families", "parent", "adoption", "foster"]),
    "older-people": ("Older people", ["older people", "elderly", "pensioner", "dementia", "age friendly", "ageing"]),
}

_PATTERNS = {slug: re.compile("|".join(re.escape(k) for k in kws), re.I) for slug, (_, kws) in TOPICS.items()}

DEFAULT_FOR_TYPE = {
    "planning": ["planning"],
    "roadworks": ["transport"],
    "policing": ["justice"],
    "council_meeting": ["governance"],
    "funding": [],
}


def classify(text: str, item_type: str | None = None, limit: int = 4) -> list[str]:
    scores: dict[str, int] = {}
    for slug, pat in _PATTERNS.items():
        hits = len(pat.findall(text or ""))
        if hits:
            scores[slug] = hits
    ranked = [s for s, _ in sorted(scores.items(), key=lambda kv: -kv[1])][:limit]
    for t in DEFAULT_FOR_TYPE.get(item_type or "", []):
        if t not in ranked:
            ranked.insert(0, t)
    return ranked[:limit]


def label(slug: str) -> str:
    return TOPICS.get(slug, (slug.replace("-", " ").title(), []))[0]
