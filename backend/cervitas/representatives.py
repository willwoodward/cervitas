"""Elected representatives: MLAs (NI Assembly AIMS API), MPs (UK Parliament Members API) and
councillors from each council's own pages (councillors.py)."""

from __future__ import annotations

import logging
import re

from . import db, http

log = logging.getLogger("cervitas.reps")

PARTY_COLOURS = {
    "democratic unionist": "#D46A4C",
    "dup": "#D46A4C",
    "sinn f": "#326760",
    "alliance": "#F6CB2F",
    "ulster unionist": "#48A5EE",
    "uup": "#48A5EE",
    "social democratic and labour": "#2AA82C",
    "sdlp": "#2AA82C",
    "traditional unionist": "#0C3A6A",
    "tuv": "#0C3A6A",
    "people before profit": "#E91D50",
    "green": "#8DC63F",
    "progressive unionist": "#1F3F7A",
    "aontú": "#44532A",
    "aontu": "#44532A",
    "independent": "#94A3B8",
}


def party_colour(party: str | None) -> str:
    p = (party or "").lower()
    for k, v in PARTY_COLOURS.items():
        if k in p:
            return v
    return "#94A3B8"


def _person(
    name: str,
    role: str,
    party: str | None,
    *,
    photo: str | None = None,
    url: str | None = None,
    area: str | None = None,
) -> dict:
    name = " ".join(name.split())
    initials = "".join(w[0] for w in re.sub(r"[^\w\s'-]", "", name).split()[:3] if w[0].isalpha()).upper()
    return {
        "name": name,
        "role": role,
        "party": party,
        "party_colour": party_colour(party),
        "initials": initials,
        "photo_url": photo,
        "url": url,
        "area": area,
    }


WESTMINSTER_2024 = [
    "Belfast East",
    "Belfast North",
    "Belfast South and Mid Down",
    "Belfast West",
    "East Antrim",
    "East Londonderry",
    "Fermanagh and South Tyrone",
    "Foyle",
    "Lagan Valley",
    "Mid Ulster",
    "Newry and Armagh",
    "North Antrim",
    "North Down",
    "South Antrim",
    "South Down",
    "Strangford",
    "Upper Bann",
    "West Tyrone",
]


def refresh() -> dict:
    out: dict = {"mlas": 0, "mps": 0, "councillors": 0}
    # MLAs
    try:
        data = http.get_json("http://data.niassembly.gov.uk/members.asmx/GetAllCurrentMembers_JSON")
        mlas = [
            _person(
                f"{m['MemberFirstName']} {m['MemberLastName']}",
                "MLA",
                m.get("PartyName"),
                photo=(m.get("MemberImgUrl") or "").replace("http://", "https://") or None,
                url=f"https://aims.niassembly.gov.uk/mlas/details.aspx?&per={m['PersonId']}&sel=1&ind=0&prv=0",
                area=m.get("ConstituencyName"),
            )
            for m in data["AllMembersList"]["Member"]
        ]
        db.cache_set("reps:mlas", mlas)
        out["mlas"] = len(mlas)
    except Exception as e:
        log.warning("MLA refresh failed: %s", e)

    # MPs: one lookup per Westminster constituency (2024 boundaries, 18 in NI)
    constituencies = WESTMINSTER_2024
    mps = []
    for c in constituencies:
        try:
            r = http.get_json(
                "https://members-api.parliament.uk/api/Location/Constituency/Search",
                params={"searchText": c, "take": 20},
            )
            for it in r.get("items", []):
                v = it["value"]
                if v["name"].lower() != c.lower() or v.get("endDate"):
                    continue
                mem = (v.get("currentRepresentation") or {}).get("member", {}).get("value")
                if mem:
                    party = (mem.get("latestParty") or {}).get("name")
                    mps.append(
                        _person(
                            mem["nameDisplayAs"],
                            "MP",
                            party,
                            photo=mem.get("thumbnailUrl"),
                            url=f"https://members.parliament.uk/member/{mem['id']}",
                            area=c,
                        )
                    )
                break
        except Exception as e:
            log.info("MP lookup failed for %s: %s", c, e)
    if mps:
        db.cache_set("reps:mps", mps)
        out["mps"] = len(mps)

    # Councillors: every council that publishes them on a page we may read (see councillors.py)
    from . import councillors

    counts = councillors.refresh(db.cache_set, db.cache_get)
    out["councillors"] = sum(counts.values())
    out["councillors_by_council"] = counts
    return out


def for_area(westminster: str | None, assembly: str | None, council_slug: str | None, dea: str | None) -> list[dict]:
    reps: list[dict] = []
    if westminster:
        reps += [m for m in (db.cache_get("reps:mps") or []) if (m["area"] or "").lower() == westminster.lower()]
    if assembly:
        reps += [m for m in (db.cache_get("reps:mlas") or []) if (m["area"] or "").lower() == assembly.lower()]
    if council_slug and dea:
        cllrs = db.cache_get(f"reps:councillors:{council_slug}") or []
        reps += [c for c in cllrs if (c["area"] or "").lower() == dea.lower()]
    return reps
