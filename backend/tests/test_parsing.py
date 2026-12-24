from datetime import UTC, datetime, timedelta

from cervitas import topics
from cervitas.items import clean_text, compute_status, to_iso
from cervitas.sources.funding import eligibility, parse_amounts
from cervitas.sources.meetings import _meeting, find_date
from cervitas.sources.roads import _tidy_road_title


def test_parse_amounts():
    assert parse_amounts("Grants of up to £10,000") == (None, 10_000)
    assert parse_amounts("Between £500 and £5k") == (500, 5_000)
    assert parse_amounts("£1.5 million available") == (1_500_000, 1_500_000)
    assert parse_amounts("No amount stated") == (None, None)


def test_eligibility():
    assert "community_group" in eligibility("Open to constituted groups and charities")
    assert "charity" in eligibility("Open to constituted groups and charities")


def test_to_iso_is_dayfirst():
    assert (to_iso("03/04/2026") or "")[:10] == "2026-04-03"
    assert to_iso(None) is None


def test_clean_text_strips_html():
    assert clean_text("<p>Hello&nbsp;<b>world</b></p>") == "Hello world"


def _row(**kw):
    base = {"type": "consultation", "starts_at": None, "ends_at": None, "closes_at": None, "status_raw": None}
    return base | kw


def test_compute_status():
    future = (datetime.now(UTC) + timedelta(days=5)).isoformat()
    past = (datetime.now(UTC) - timedelta(days=5)).isoformat()
    assert compute_status(_row(closes_at=future)) == "open"
    assert compute_status(_row(closes_at=past)) == "closed"
    assert compute_status(_row(type="event", starts_at=future)) == "upcoming"
    assert compute_status(_row(type="council_meeting", starts_at=past)) == "past"
    assert compute_status(_row(type="roadworks", starts_at=past, ends_at=future)) == "current"


def test_meeting_title_normalised():
    it = _meeting("belfast", "meetings-belfast", "December Audit Committee 18:30", datetime(2026, 12, 3), "https://x")
    assert it.title.startswith("Audit Committee")
    assert "18:30" not in it.title
    assert it.starts_at and "T18:30" in it.starts_at


def test_find_date():
    d = find_date("Minutes_14_January_2026.pdf")
    assert d is not None and (d.year, d.month, d.day) == (2026, 1, 14)


def test_tidy_road_title():
    assert _tidy_road_title("  MAIN STREET,   BALLYMENA ") != ""


def test_topics_classify():
    assert "transport" in topics.classify("New bus lanes and cycle routes for Belfast")


def test_gazetteer_names_are_tidied():
    from cervitas.geo import _tidy_places

    raw = [
        {"name": n, "lat": 1.0, "lng": 2.0, "pop": 5} for n in ("Belfast City", "Derry City", "Clogh Mills", "Toome")
    ]
    names = [p["name"] for p in _tidy_places(raw)]
    assert names[:2] == ["Belfast", "Derry~Londonderry"]
    assert "Londonderry" in names and "Cloughmills" in names and "Toome" in names


def test_mla_links_include_aims_parameters():
    import inspect

    from cervitas import representatives

    # Without sel/ind/prv, AIMS redirects to an error page (that still returns HTTP 200).
    assert "&sel=1&ind=0&prv=0" in inspect.getsource(representatives)
