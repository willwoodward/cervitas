"""Councillor parsers, run against saved copies of each council's page (no network)."""

from pathlib import Path

import pytest

from cervitas import councillors as C
from cervitas import geo

FIX = Path(__file__).parent / "fixtures" / "councillors"

# slug: (minimum people, share with a party, share with a phone)
EXPECT = {
    "antrim-newtownabbey": (38, 0.9, 0.8),
    "armagh-banbridge-craigavon": (36, 0.9, 0.8),
    "causeway-coast-glens": (38, 0.9, 0.7),
    "fermanagh-omagh": (38, 0.0, 0.0),  # its list gives names and DEAs only
    "lisburn-castlereagh": (38, 0.9, 0.9),
    "mid-east-antrim": (36, 0.9, 0.8),
    "newry-mourne-down": (35, 0.9, 0.9),
}


def _people(slug: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for html in (FIX / f"{slug}.html").read_text().split("<!--page-->"):
        if html.strip():
            for p in C.parse_lines(
                C._lines(html), geo.deas_for_council(slug), surname_first=slug == "newry-mourne-down"
            ):
                out.setdefault(p["name"], p)
    return out


@pytest.mark.parametrize("slug", sorted(EXPECT))
def test_listing_parses(slug):
    least, party, phone = EXPECT[slug]
    people = _people(slug)
    deas = {d.lower() for d in geo.deas_for_council(slug)}
    assert len(people) >= least
    assert all((p["area"] or "").lower() in deas for p in people.values()), "every councillor has a real DEA"
    assert sum(1 for p in people.values() if p["party"]) >= party * len(people)
    assert sum(1 for p in people.values() if p["phone"]) >= phone * len(people)
    assert not [n for n in people if not 2 <= len(n.split()) <= 4], "names look like names"


def test_details():
    an = _people("antrim-newtownabbey")
    assert an["Matthew Magill"]["party"] == "DUP" and an["Matthew Magill"]["area"] == "Airport"
    lc = _people("lisburn-castlereagh")
    assert lc["Samantha Burns"]["email"] == "samantha.burns@lisburncastlereagh.gov.uk"  # split over two lines
    assert "Brian Higginson" in lc  # "(Mayor)" / "(ex officio)" stripped, one entry
    nmd = _people("newry-mourne-down")
    assert nmd["Declan McAteer"]["area"] == "Crotlieve"  # "Surname, First"


def test_party_names():
    assert C.party_name("APNI") == "Alliance" and C.party_name("SF") == "Sinn Féin"
    assert C.party_name("Democratic Unionist Party") == "DUP" and C.party_name("Address") is None


# slug: share of councillors who should get a photo (those whose list shows photos)
PHOTOS = {
    "antrim-newtownabbey": 0.95,  # photos are CSS backgrounds, some with brackets in the file name
    "armagh-banbridge-craigavon": 0.95,
    "ards-north-down": 0.85,  # a few have no photo on the council's page
    "causeway-coast-glens": 0.95,
    "lisburn-castlereagh": 0.95,
    "mid-east-antrim": 0.9,
    "newry-mourne-down": 0.95,
}


@pytest.mark.parametrize("slug", sorted(PHOTOS))
def test_photos_matched(slug):
    import re
    from urllib.parse import unquote

    got: dict[str, str] = {}
    names: list[str] = []
    for html in (FIX / f"{slug}.html").read_text().split("<!--page-->"):
        if not html.strip():
            continue
        found = C.parse_lines(
            C._lines(html),
            geo.deas_for_council(slug),
            surname_first=slug == "newry-mourne-down",
            headings=slug != "ards-north-down",
        )
        names += [p["name"] for p in found]
        got |= C.photos_for(html, "https://example.gov.uk/list/", [p["name"] for p in found])
    names = list(dict.fromkeys(names))
    assert len(got) >= PHOTOS[slug] * len(names)
    assert len(set(got.values())) == len(got), "no photo is given to two people"
    # Wherever a photo's file path names a councillor, it went to that councillor.
    surname = {n: C._norm_words(n).split()[-1] for n in names}
    for name, url in got.items():
        words = set(re.findall(r"[a-z]+", C._norm_words(unquote(url.split("?")[0]).replace("+", " "))))
        named = [n for n, s in surname.items() if len(s) > 3 and s in words]
        assert not named or name in named, (name, url)
    assert all(u.startswith("https://") for u in got.values())


def test_refresh_falls_back_on_seed(monkeypatch):
    """A council we can't reach, with no list stored yet, starts from its committed seed copy."""

    def down(slug):
        raise TimeoutError

    monkeypatch.setattr(C, "SOURCES", {"derry-strabane": down, "fermanagh-omagh": down})
    store: dict = {}
    counts = C.refresh(store.__setitem__, store.get)
    assert counts == {"derry-strabane": 40}  # fermanagh-omagh has no seed
    assert all(p["council_slug"] == "derry-strabane" for p in store["reps:councillors:derry-strabane"])
    # A list already stored is kept, not replaced by the seed.
    store["reps:councillors:derry-strabane"] = ["kept"]
    assert C.refresh(store.__setitem__, store.get) == {}
    assert store["reps:councillors:derry-strabane"] == ["kept"]
