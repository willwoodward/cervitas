"""Libraries NI: branch pages from the sitemap, one-off events from each branch's table (no network)."""

from datetime import UTC, datetime
from pathlib import Path

from cervitas.sources import libraries as L

FIX = Path(__file__).parent / "fixtures" / "libraries"
URL = "https://www.librariesni.org.uk/libraries/county-antrim/antrim-library/"


def test_branch_urls_skip_mobile_and_service_pages():
    xml = "".join(
        f"<loc>https://www.librariesni.org.uk/libraries/{p}/</loc>"
        for p in [
            "county-antrim",
            "county-antrim/antrim-library",
            "mobile-libraries/belfast-mobile",
            "libraries-making-a-difference/autism",
        ]
    )
    assert L.branch_urls(xml) == [URL]


def test_parse_branch_keeps_one_off_events_only():
    lib, events = L.parse_branch(
        (FIX / "antrim-library.html").read_text(), URL, today=datetime(2026, 12, 25, tzinfo=UTC)
    )
    assert lib["name"] == "Antrim Library"
    assert lib["postcode"] == "BT41 4AE"
    assert "Antrim Antrim" not in (lib["address"] or "")
    titles = [e["title"] for e in events]
    assert "Brew Monday" in titles
    assert not any("Rhythm and Rhyme" in t or "Knit and Natter" in t for t in titles), "weekly groups left out"
    assert all((e["end"] - e["start"]).days <= L.MAX_DAYS for e in events)


def test_parse_when():
    noon, evening = L.parse_when("18/01/2027 12 noon"), L.parse_when("26/01/2027 6:30pm")
    assert noon and noon.hour == 12
    assert evening and evening.hour == 18
    assert L.parse_when("not a date") is None
