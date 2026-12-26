"""Source health: notice when a scraper quietly stops finding things, without crying wolf.

The rule (unit-tested in tests/test_health.py):
- A run is *bad* if it errored, or found nothing when the source usually finds 3+, or found under a fifth of
  its usual count when that's 20+. "Usual" is the median of earlier good runs (not the two latest).
- A source is *failing* after 2 bad runs in a row; one bad run is only a *warning* (sites have blips).
- New sources (fewer than 3 runs) and sources no longer registered never raise anything.
- One GitHub issue per source: a failing source with an open issue gets a comment, never a second issue;
  the issue is closed when the source recovers, or when it was removed on purpose.

`cervitas health` prints what it would do (dry run). Only `--apply` with GITHUB_TOKEN and GITHUB_REPOSITORY
set talks to GitHub; the workflow runs it without `--apply`.
"""

from __future__ import annotations

import os
import statistics
from collections.abc import Iterable
from dataclasses import dataclass, field

from . import db

LABEL = "source-health"
MIN_RUNS = 3
KEEP_RUNS = 40


@dataclass
class Run:
    run_at: str
    ok: bool
    count: int
    error: str | None = None


@dataclass
class Status:
    source: str
    name: str
    state: str  # ok | warning | failing | new | removed | unreachable
    usual: float | None
    latest: Run | None
    reason: str = ""


@dataclass
class Action:
    kind: str  # open | comment | close
    source: str
    title: str
    body: str
    issue: int | None = None


@dataclass
class Plan:
    actions: list[Action] = field(default_factory=list)


def usual(runs: list[Run]) -> float | None:
    """Median count of the good runs before the two latest (runs are newest first)."""
    base = [r.count for r in runs[2:12] if r.ok]
    return statistics.median(base) if base else None


def is_bad(run: Run, typical: float | None) -> tuple[bool, str]:
    if not run.ok:
        return True, f"the scraper failed: {(run.error or 'unknown error')[:200]}"
    if typical is not None and typical >= 3 and run.count == 0:
        return True, f"found nothing (usually about {typical:g})"
    if typical is not None and typical >= 20 and run.count < typical / 5:
        return True, f"found only {run.count} (usually about {typical:g})"
    return False, ""


def assess(source: str, name: str, runs: list[Run], registered: bool) -> Status:
    """Status for one source from its runs, newest first."""
    latest = runs[0] if runs else None
    if not registered:
        return Status(source, name, "removed", None, latest)
    if len(runs) < MIN_RUNS:
        return Status(source, name, "new", None, latest)
    typical = usual(runs)
    bad0, why0 = is_bad(runs[0], typical)
    bad1, _ = is_bad(runs[1], typical)
    if bad0 and bad1:
        return Status(source, name, "failing", typical, latest, why0)
    if bad0:
        return Status(source, name, "warning", typical, latest, why0)
    return Status(source, name, "ok", typical, latest)


def title_for(source: str) -> str:
    return f"Source failing: {source}"


def plan(statuses: Iterable[Status], open_issues: dict[str, int]) -> Plan:
    """What to do on GitHub. `open_issues` maps source id -> open issue number."""
    out = Plan()
    for s in statuses:
        issue = open_issues.get(s.source)
        if s.state == "failing":
            body = (
                f"**{s.name}** (`{s.source}`) has had two bad runs in a row: {s.reason}.\n\n"
                f"Last run: {s.latest.run_at if s.latest else 'unknown'}. "
                f"Check locally with `uv run cervitas check-sources {s.source}`.\n\n"
                "This issue closes itself when the source recovers."
            )
            if issue:
                out.actions.append(
                    Action("comment", s.source, title_for(s.source), f"Still failing: {s.reason}.", issue)
                )
            else:
                out.actions.append(Action("open", s.source, title_for(s.source), body))
        elif issue and s.state in ("ok", "removed", "unreachable"):
            why = {
                "ok": "is working again",
                "removed": "was removed",
                "unreachable": "is now skipped (its site doesn't answer GitHub)",
            }[s.state]
            out.actions.append(Action("close", s.source, title_for(s.source), f"`{s.source}` {why}. Closing.", issue))
    return out


# --------------------------------------------------------------------------- storage


def record_run(source: str, run_at: str, ok: bool, count: int, error: str | None) -> None:
    with db.tx() as c:
        c.execute(
            "INSERT INTO source_runs(source_id, run_at, ok, count, error) VALUES(?,?,?,?,?)",
            (source, run_at, int(ok), count, (error or "")[:500] or None),
        )
        c.execute(
            "DELETE FROM source_runs WHERE source_id=? AND run_at NOT IN "
            "(SELECT run_at FROM source_runs WHERE source_id=? ORDER BY run_at DESC LIMIT ?)",
            (source, source, KEEP_RUNS),
        )


def runs_for(source: str) -> list[Run]:
    rows = db.query(
        "SELECT run_at, ok, count, error FROM source_runs WHERE source_id=? ORDER BY run_at DESC LIMIT ?",
        (source, KEEP_RUNS),
    )
    return [Run(r["run_at"], bool(r["ok"]), r["count"] or 0, r["error"]) for r in rows]


def statuses() -> list[Status]:
    from .sources import REGISTRY
    from .sources.base import looks_blocked

    names = {r["id"]: r["name"] for r in db.query("SELECT id, name FROM sources")}
    ids = set(REGISTRY) | {r["source_id"] for r in db.query("SELECT DISTINCT source_id FROM source_runs")}
    out = []
    for sid in sorted(ids):
        name = REGISTRY[sid].name if sid in REGISTRY else names.get(sid, sid)
        runs = runs_for(sid)
        if sid in REGISTRY and not REGISTRY[sid].ci_reachable:
            # Doesn't answer GitHub's servers, so the hosted run skips it: never an alarm.
            out.append(
                Status(
                    sid,
                    name,
                    "unreachable",
                    None,
                    runs[0] if runs else None,
                    "its website doesn't answer our hosted daily check",
                )
            )
            continue
        if sid in REGISTRY and REGISTRY[sid].ci_blocked_sometimes:
            # Refusals from a site that blocks some servers aren't faults: leave them out of the judgement.
            if runs and not runs[0].ok and looks_blocked(runs[0].error):
                out.append(
                    Status(
                        sid,
                        name,
                        "unreachable",
                        None,
                        runs[0],
                        "its website refused today's hosted check (it sometimes does)",
                    )
                )
                continue
            runs = [r for r in runs if r.ok or not looks_blocked(r.error)]
        out.append(assess(sid, name, runs, sid in REGISTRY))
    return out


def export() -> list[dict]:
    """For the public source-health page."""
    return [
        {
            "id": s.source,
            "name": s.name,
            "state": s.state,
            "usual": s.usual,
            "last_run_at": s.latest.run_at if s.latest else None,
            "last_ok": s.latest.ok if s.latest else None,
            "last_count": s.latest.count if s.latest else None,
            "reason": s.reason,
        }
        for s in statuses()
        if s.state != "removed"
    ]


# --------------------------------------------------------------------------- GitHub (only with --apply)


class GitHub:
    """Minimal issues client, for `cervitas health --apply` (the daily workflow, on runs that fetched)."""

    def __init__(self, token: str, repo: str) -> None:
        import httpx

        self.c = httpx.Client(
            base_url=f"https://api.github.com/repos/{repo}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            timeout=30,
        )

    def open_issues(self) -> dict[str, int]:
        r = self.c.get("/issues", params={"labels": LABEL, "state": "open", "per_page": 100})
        r.raise_for_status()
        prefix = title_for("")
        return {i["title"][len(prefix) :]: i["number"] for i in r.json() if i["title"].startswith(prefix)}

    def do(self, a: Action) -> None:
        if a.kind == "open":
            self.c.post("/issues", json={"title": a.title, "body": a.body, "labels": [LABEL]}).raise_for_status()
        elif a.kind == "comment":
            self.c.post(f"/issues/{a.issue}/comments", json={"body": a.body}).raise_for_status()
        elif a.kind == "close":
            self.c.post(f"/issues/{a.issue}/comments", json={"body": a.body}).raise_for_status()
            self.c.patch(f"/issues/{a.issue}", json={"state": "closed"}).raise_for_status()


def run(apply: bool = False) -> Plan:
    sts = statuses()
    gh = None
    if apply:
        token, repo = os.getenv("GITHUB_TOKEN"), os.getenv("GITHUB_REPOSITORY")
        if not (token and repo):
            raise SystemExit("--apply needs GITHUB_TOKEN and GITHUB_REPOSITORY")
        gh = GitHub(token, repo)
    p = plan(sts, gh.open_issues() if gh else {})
    for a in p.actions:
        print(f"{'' if gh else '[dry run] would '}{a.kind} issue for {a.source}: {a.body.splitlines()[0]}")
        if gh:
            gh.do(a)
    if not p.actions:
        print("All sources healthy enough: nothing to raise.")
    for s in sts:
        if s.state in ("warning", "failing"):
            print(f"  {s.state:8} {s.source}: {s.reason}")
    return p
