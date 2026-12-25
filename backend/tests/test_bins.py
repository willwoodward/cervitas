"""Bin-day parsers against saved council pages (addresses redacted), and the pattern maths."""

from datetime import date
from pathlib import Path

from cervitas import bins as B

FIX = Path(__file__).parent / "fixtures" / "bins"
TODAY = date(2026, 12, 25)


def read(name: str) -> str:
    return (FIX / name).read_text()


def by_kind(bs: list[B.Bin]) -> dict[str, B.Bin]:
    return {b.kind: b for b in bs}


def test_azure_reads_the_stated_pattern():
    bs = by_kind(B.parse_azure(read("ards-calendar.html"), TODAY))
    assert set(bs) == {"general", "recycling", "garden", "glass"}  # "Trade: no live container" is skipped
    assert (bs["general"].weekday, bs["general"].every, bs["general"].anchor) == (3, 2, "2026-12-31")
    assert bs["recycling"].anchor == "2027-01-07"  # across the new year
    assert bs["glass"].every == 4


def test_isl_grid():
    bs = by_kind(B.parse_isl(read("lisburn-view.html"), TODAY))
    assert bs["general"].weekday == 2 and bs["general"].every == 2  # Wednesdays, alternate weeks
    assert bs["general"].name == "General waste bin"
    assert bs["recycling"].weekday == 2 and bs["recycling"].every == 2
    g = date.fromisoformat(bs["general"].anchor or "").toordinal() // 7 % 2
    r = date.fromisoformat(bs["recycling"].anchor or "").toordinal() // 7 % 2
    assert g != r, "the two bins alternate"


def test_abc_uses_the_usual_weekday_despite_holiday_shift():
    bs = by_kind(B.parse_abc(read("abc-result.html")))
    gen = bs["general"]
    assert gen.weekday == 4 and gen.every == 2  # Fridays, though the first listed date is a Saturday
    assert "2027-01-02" in gen.dates  # the holiday date is kept for display
    assert bs["recycling"].every == 2 and bs["garden"].every == 2


def test_antrim_newtownabbey_uses_stated_frequency_for_single_dates():
    bs = by_kind(B.parse_an(read("an-schedule.html")))
    assert bs["recycling"].every == 1 and bs["recycling"].weekday == 0  # wheelie boxes weekly, Mondays
    assert bs["general"].every == 2 and bs["garden"].every == 2  # one date each; FAQ says fortnightly


def test_whitespace():
    bs = by_kind(B.parse_whitespace(read("mea-schedule.html")))
    assert bs["general"].weekday == 4 and bs["general"].every == 2
    assert bs["garden"].weekday == 4


def test_newry_round_code_gives_the_weekday():
    bs, pdf = B.parse_nmd(read("nmd-search.html"))
    assert bs[0].weekday == 0 and pdf and pdf.endswith("MON-Z1.pdf")


def test_signature_separates_alternate_weeks():
    a = [B.Bin("Grey", "general", "", 3, 2, "2026-12-31")]
    b = [B.Bin("Grey", "general", "", 3, 2, "2027-01-07")]
    c = [B.Bin("Grey", "general", "", 3, 2, "2027-01-14")]
    assert B.signature(a) != B.signature(b) and B.signature(a) == B.signature(c)


def test_year_inference_spans_new_year():
    assert B.year_for(2, 1, TODAY) == date(2027, 1, 2)
    assert B.year_for(20, 12, TODAY) == date(2026, 12, 20)


def test_grid_points_snap_and_dedupe():
    a = B.point_id("x", 1, 54.6012, -5.9301)
    b = B.point_id("x", 1, 54.6013, -5.9302)
    assert a[0] == b[0]


def test_densify_adds_a_midpoint_between_disagreeing_neighbours(monkeypatch):
    from cervitas import db

    monkeypatch.setattr(B.geo, "council_at", lambda lat, lng: "ards-north-down")
    p1 = B.point_id("ards-north-down", 0, 54.60, -5.70)
    p2 = B.point_id("ards-north-down", 0, 54.60, -5.70 + B.DLNG)
    with db.tx() as c:
        c.execute("DELETE FROM bin_points WHERE council='ards-north-down' AND id LIKE 'ards-north-down:%'")
        for pid, lat, lng in (p1, p2):
            c.execute(
                "INSERT INTO bin_points(id, council, level, lat, lng, status, sig) VALUES(?,?,?,?,?,?,?)",
                (pid, "ards-north-down", 0, lat, lng, "done", "a" if pid == p1[0] else "b"),
            )
    row = dict(db.query("SELECT * FROM bin_points WHERE id=?", (p1[0],))[0])
    assert B._densify(row, "a") == 1
    mid = db.query("SELECT level, priority FROM bin_points WHERE council='ards-north-down' AND level=1")
    assert len(mid) == 1 and mid[0]["priority"] == -1
    assert B._densify(row, "a") == 0, "never added twice"
    with db.tx() as c:
        c.execute("DELETE FROM bin_points WHERE council='ards-north-down'")
