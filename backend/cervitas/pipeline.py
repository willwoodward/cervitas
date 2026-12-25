"""Ingest orchestration + post-processing (dedupe, housekeeping, enrichment)."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from . import db
from .items import clean_text
from .sources import REGISTRY, run_source
from .sources.base import in_ci

log = logging.getLogger("cervitas.pipeline")

DUPE = 2  # items.hidden value for automatically-suppressed duplicates (1 = hidden by an editor)


def ingest(ids: list[str], workers: int = 6) -> list[dict]:
    srcs = [REGISTRY[i] for i in ids]
    if in_ci():
        skipped = [s.id for s in srcs if not s.ci_reachable]
        if skipped:
            log.info("skipping sources that don't answer GitHub's servers: %s", ", ".join(skipped))
        srcs = [s for s in srcs if s.ci_reachable]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(run_source, srcs))


def due_sources() -> list[str]:
    rows = {r["id"]: r for r in db.query("SELECT id, last_run_at FROM sources")}
    now = datetime.now(UTC)
    due = []
    for s in REGISTRY.values():
        last = rows.get(s.id)
        if not last or not last["last_run_at"]:
            due.append(s.id)
            continue
        if now - datetime.fromisoformat(last["last_run_at"]) >= timedelta(hours=s.every_hours):
            due.append(s.id)
    return due


def _norm_title(s: str) -> str:
    s = clean_text(s).lower()
    s = re.sub(r"\b(consultation|on|the|a|an|of|for|and|call for evidence|public)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def dedupe_consultations() -> int:
    """The same consultation is often published on a department site AND Citizen Space.
    Keep the richest copy (has closing date, longest body), suppress the rest."""
    rows = db.query(
        "SELECT id, source_id, title, closes_at, length(coalesce(body,'')) AS blen, hidden, extra "
        "FROM items WHERE type='consultation' AND hidden IN (0, 2)"
    )
    groups = defaultdict(list)
    for r in rows:
        groups[_norm_title(r["title"])].append(r)
    changed = 0
    with db.tx() as c:
        for g in groups.values():
            if len(g) < 2:
                if g[0]["hidden"] == DUPE:
                    c.execute("UPDATE items SET hidden=0 WHERE id=?", (g[0]["id"],))
                continue
            # prefer department pages (richer), then those with a closing date, then longer body
            best = max(g, key=lambda r: (r["source_id"].startswith("dept-"), bool(r["closes_at"]), r["blen"]))
            respond = next(
                (r for r in g if r["source_id"].startswith("citizenspace") or r["source_id"] == "niassembly-consult"),
                None,
            )
            for r in g:
                want = 0 if r["id"] == best["id"] else DUPE
                if r["hidden"] != want:
                    c.execute("UPDATE items SET hidden=? WHERE id=?", (want, r["id"]))
                    changed += 1
            if not best["closes_at"]:
                other = next((r for r in g if r["closes_at"]), None)
                if other:
                    c.execute("UPDATE items SET closes_at=? WHERE id=?", (other["closes_at"], best["id"]))
            if respond and respond["id"] != best["id"]:
                c.execute(
                    "UPDATE items SET extra=json_set(extra, '$.respond_url', (SELECT url FROM items WHERE id=?)) "
                    "WHERE id=? AND json_extract(extra, '$.respond_url') IS NULL",
                    (respond["id"], best["id"]),
                )
    return changed


def housekeeping() -> int:
    """Drop stale volatile items (finished roadworks, items that vanished from their source)."""
    cutoff = (datetime.now(UTC) - timedelta(days=21)).isoformat()
    with db.tx() as c:
        n = c.execute("DELETE FROM items WHERE type='roadworks' AND last_seen_at < ?", (cutoff,)).rowcount
        n += c.execute(
            "DELETE FROM items WHERE type='roadworks' AND ends_at IS NOT NULL AND ends_at < ?", (cutoff,)
        ).rowcount
        c.execute("DELETE FROM items_fts WHERE id NOT IN (SELECT id FROM items)")
    return n


def post_process(enrich: bool = True) -> dict:
    out = {"deduped": dedupe_consultations(), "removed_stale": housekeeping()}
    if enrich:
        from . import enrich as enrich_mod

        # Summaries are a nice-to-have: never let them fail an ingest run (the data still gets saved).
        try:
            out["enriched"] = enrich_mod.run()
        except Exception as e:
            log.warning("LLM enrichment failed, keeping source summaries: %s", e)
            out["enriched"] = {"enriched": 0, "error": str(e)[:200]}
    return out
