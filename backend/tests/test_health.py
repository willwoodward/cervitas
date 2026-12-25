"""The source-health alert rule: alerts only for real, repeated breakage, and one issue per source."""

from cervitas import health
from cervitas.health import Run, assess, plan


def runs(*counts, errors=()):
    """Newest first. A count of None means the run errored."""
    return [
        Run(f"2026-12-{30 - i:02d}T05:00:00+00:00", c is not None, c or 0, "boom" if c is None else None)
        for i, c in enumerate(counts)
    ]


def test_healthy_source_is_ok():
    assert assess("s", "S", runs(40, 41, 39, 40, 42), True).state == "ok"


def test_one_bad_run_is_only_a_warning():
    st = assess("s", "S", runs(0, 41, 39, 40, 42), True)
    assert st.state == "warning" and "found nothing" in st.reason


def test_two_bad_runs_in_a_row_is_failing():
    st = assess("s", "S", runs(0, None, 39, 40, 42), True)
    assert st.state == "failing"


def test_bad_then_recovered_is_ok():
    assert assess("s", "S", runs(40, 0, 39, 40), True).state == "ok"


def test_small_or_naturally_empty_sources_dont_alert():
    # A source that usually finds 0-2 things (e.g. a council's occasional consultations) can find none.
    assert assess("s", "S", runs(0, 0, 1, 0, 2), True).state == "ok"


def test_big_drop_counts_as_bad():
    assert assess("s", "S", runs(3, 2, 300, 310, 290), True).state == "failing"
    assert assess("s", "S", runs(150, 140, 300, 310, 290), True).state == "ok"  # half is fine


def test_new_and_removed_sources_never_alert():
    assert assess("s", "S", runs(None, None), True).state == "new"
    st = assess("gone", "Gone", runs(None, None, None, None), False)
    assert st.state == "removed"
    assert plan([st], {}).actions == []


def test_plan_opens_once_then_comments_then_closes():
    failing = assess("s", "S", runs(0, 0, 40, 40), True)
    first = plan([failing], {})
    assert [a.kind for a in first.actions] == ["open"]
    again = plan([failing], {"s": 12})
    assert [(a.kind, a.issue) for a in again.actions] == [("comment", 12)], "never a second issue"
    fixed = plan([assess("s", "S", runs(40, 0, 40, 40), True)], {"s": 12})
    assert [(a.kind, a.issue) for a in fixed.actions] == [("close", 12)]
    removed = plan([assess("s", "S", runs(0, 0, 40), False)], {"s": 12})
    assert [a.kind for a in removed.actions] == ["close"]


def test_warning_does_nothing_on_github():
    assert plan([assess("s", "S", runs(0, 40, 40, 40), True)], {}).actions == []


def test_dry_run_never_touches_github(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("GitHub must not be called in a dry run")

    monkeypatch.setattr(health, "GitHub", boom)
    monkeypatch.setattr(health, "statuses", lambda: [assess("s", "S", runs(0, 0, 40, 40), True)])
    p = health.run(apply=False)
    assert [a.kind for a in p.actions] == ["open"]
    assert "[dry run] would open" in capsys.readouterr().out


def test_sometimes_blocked_source_is_not_an_alarm(monkeypatch):
    """A site that refuses some of GitHub's servers: a 403 shows as unreachable, never failing."""
    from cervitas import health
    from cervitas.sources import REGISTRY

    sid = "events-derry-strabane"
    assert REGISTRY[sid].ci_blocked_sometimes
    good = [health.Run(f"2026-12-{d:02d}T05:00:00", True, 9, None) for d in range(1, 10)]
    refused = health.Run("2026-12-25T05:00:00", False, 0, "HTTPStatusError: Client error '403 Forbidden'")
    runs = {sid: [refused, refused, *good]}
    monkeypatch.setattr(health, "runs_for", lambda s: runs.get(s, []))
    st = next(s for s in health.statuses() if s.source == sid)
    assert st.state == "unreachable"
    # A real fault (not a refusal) is still judged as usual.
    broken = health.Run("2026-12-25T05:00:00", False, 0, "ValueError: page layout changed")
    runs[sid] = [broken, broken, *good]
    st = next(s for s in health.statuses() if s.source == sid)
    assert st.state == "failing"
