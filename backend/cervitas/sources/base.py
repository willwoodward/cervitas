"""Source ("rake") base class and registry."""

from __future__ import annotations

import logging
import os
import time
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .. import db
from ..items import Item, upsert

log = logging.getLogger("cervitas.sources")


@dataclass
class Source:
    id: str
    name: str  # publisher name shown to users, e.g. "Department for Infrastructure"
    url: str  # human-facing homepage for the source
    kind: str  # item type it mostly produces
    fetch: Callable[[], Iterable[Item]]
    every_hours: float = 6
    group: str = "core"
    hidden_by_default: bool = False
    # False when the site doesn't answer GitHub's servers (it works from a home connection). The hosted
    # daily run skips it, and source health shows it as unreachable rather than raising alarms.
    # Never try to get round this: it's the site's choice.
    ci_reachable: bool = True
    # True when the site refuses some of GitHub's servers but not others (403s or timeouts some days). The
    # hosted run still tries it; a refusal isn't an alarm and isn't retried or worked round.
    ci_blocked_sometimes: bool = False
    # True when finding nothing is normal (e.g. community submissions), so the strict CI check allows it.
    may_be_empty: bool = False


def looks_blocked(error: str | None) -> bool:
    """A refusal (403) or no answer at all: what a site that blocks some servers does."""
    return bool(error) and any(k in error for k in ("403", "Timeout", "timed out"))


def in_ci() -> bool:
    return os.getenv("GITHUB_ACTIONS") == "true"


REGISTRY: dict[str, Source] = {}


def register(src: Source) -> Source:
    if src.id in REGISTRY:
        raise ValueError(f"duplicate source id {src.id}")
    REGISTRY[src.id] = src
    return src


def run_source(src: Source) -> dict:
    t0 = time.monotonic()
    ok, err, count = True, None, 0
    try:
        items = list(src.fetch())
        count = upsert(items, hidden_by_default=src.hidden_by_default)
    except Exception as e:  # one broken site must never stop the others
        ok, err = False, f"{type(e).__name__}: {e}"
        log.warning("source %s failed: %s\n%s", src.id, err, traceback.format_exc(limit=3))
    dur = round(time.monotonic() - t0, 2)
    with db.tx() as c:
        c.execute(
            """INSERT INTO sources(id,name,url,type,last_run_at,last_ok,last_error,last_count,duration_s)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, url=excluded.url, type=excluded.type,
               last_run_at=excluded.last_run_at, last_ok=excluded.last_ok, last_error=excluded.last_error,
               last_count=CASE WHEN excluded.last_ok=1 THEN excluded.last_count ELSE sources.last_count END,
               duration_s=excluded.duration_s""",
            (src.id, src.name, src.url, src.kind, db.now_iso(), int(ok), err, count, dur),
        )
    from ..health import record_run

    record_run(src.id, db.now_iso(), ok, count, err)
    return {"id": src.id, "ok": ok, "count": count, "error": err, "seconds": dur}
