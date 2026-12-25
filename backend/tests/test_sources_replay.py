"""Every source's parser, run against its recorded responses (tests/fixtures/sources, made with
`uv run cervitas record-fixtures`). No network: a change that breaks a parser fails here, in CI, before
the daily run would quietly find nothing.

Counts can drift as dates pass (sources skip past events), so a parser passes if it still finds at least
a third of what it found when recorded. Re-record when a site changes on purpose."""

import re

import httpx
import pytest

from cervitas import replay
from cervitas.sources import REGISTRY

RECORDED = [s for s in replay.recorded() if s in REGISTRY]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("replay tests must not touch the network")

    monkeypatch.setattr(httpx.Client, "send", refuse)


@pytest.mark.parametrize("source", RECORDED)
def test_parser_still_finds_items(source):
    with replay.replaying(source) as fx:
        items = list(REGISTRY[source].fetch())
    want = fx["count"]
    if want == 0:
        assert items == [] or all(i.title for i in items)
        return
    floor = 1 if fx.get("partial") else max(1, want // 3)
    assert len(items) >= floor, f"{source}: found {len(items)}, recorded {want}"
    assert all(i.title and i.url for i in items), "every item has a title and a link"
    assert len({i.id for i in items}) >= len(items) * 0.9, "ids are (nearly) unique"


def test_fixtures_exist_for_most_sources():
    assert len(RECORDED) >= len(REGISTRY) * 0.6, "record fixtures with `uv run cervitas record-fixtures`"


def test_event_dates_without_a_year():
    from datetime import date

    from cervitas.sources.councils_web import TIME_RE, _yearless_dates

    today = date(2026, 12, 25)
    assert _yearless_dates("Tue, 5 January - Tue, 23 March", "/events/2027/january/x/", today) == [
        date(2027, 1, 5),
        date(2027, 3, 23),
    ]
    assert _yearless_dates("Fri, 16 October - Sun, 4 April", "/events/x/", today)[1] == date(2027, 4, 4)
    m = TIME_RE.search("Cost: £22.50 | 10.00AM - 12.00PM")
    assert m and m.groups() == ("10", "00", "AM"), "a price is not a time"


def test_event_price():
    from cervitas.sources.councils_web import price_of

    assert price_of("Cost: | FREE") == "free"
    assert price_of("Tickets £12.50") == "paid"
    assert price_of("Free parking on site") is None
    assert price_of("Family fun day") is None


def test_planned_roadworks_rows():
    from cervitas.sources.roads import parse_planned

    fx = replay.load("trafficwatchni")
    table = next(e["json"]["table"] for e in fx["responses"] if e.get("path") == "twni")
    items = parse_planned(table)
    assert len(items) > 100, "the 21-day search lists far more than today's map"
    assert all(i.external_id.startswith("ROAD_WORKS:") and i.title for i in items)
    assert sum(1 for i in items if i.lat) > len(items) * 0.8, "most are placed at a town"
    assert all(i.extra["approx_location"] for i in items)


def test_mid_ulster_weekly_list():
    import base64

    from cervitas.sources.planning import _mu_week, parse_mu_docx

    fx = replay.load("planning-mid-ulster")
    docx = next(base64.b64decode(e["body"]) for e in fx["responses"] if ".docx" in e["path"])
    rows = parse_mu_docx(docx)
    assert len(rows) > 5 and all(r["reference"].startswith("LA09/") for r in rows)
    assert not any("agent" in k for r in rows for k in r), "agent names and addresses are not kept"
    assert not any(re.search(r"[a-z][A-Z][a-z]", r["address"]) for r in rows), "line breaks become separators"
    assert _mu_week("x-30-Nov-4-December-2026.docx.aspx") == (2026, 12, 4)
