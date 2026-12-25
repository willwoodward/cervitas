"""Every source's parser, run against its recorded responses (tests/fixtures/sources, made with
`uv run cervitas record-fixtures`). No network: a change that breaks a parser fails here, in CI, before
the daily run would quietly find nothing.

Counts can drift as dates pass (sources skip past events), so a parser passes if it still finds at least
a third of what it found when recorded. Re-record when a site changes on purpose."""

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
