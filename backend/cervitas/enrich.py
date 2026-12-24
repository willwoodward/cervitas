"""Optional LLM pass: plain-English summaries, topic tags, "who it affects" and local areas.

Uses the Anthropic SDK with its default credential resolution (ANTHROPIC_API_KEY, or an
`ant auth login` profile). If no credentials are available the pass is skipped and the
keyword classifier's tags + the source's own summary are used instead.
"""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel, Field

from . import config, db
from .councils import match
from .items import clean_text, truncate
from .topics import TOPICS

log = logging.getLogger("cervitas.enrich")

ENRICH_TYPES = ("consultation", "funding", "event")
BATCH = 12

SYSTEM = f"""You write for Cervitas NI, a service that tells people in Northern Ireland what their
government is doing, in plain English. Readers range from community-group volunteers to people who
rarely go online. For each item you are given, produce:

- summary: one or two sentences (max 45 words) saying what it is about and why someone might care.
  Plain English, no jargon, no acronyms without expansion, no hype, never invent facts.
- who_affected: a short phrase naming who it most affects (e.g. "Farmers and landowners",
  "Parents of primary school children", "Everyone in Northern Ireland").
- topics: 1-3 slugs chosen ONLY from: {", ".join(TOPICS)}
- local_areas: NI council areas or towns this item is specifically about. Empty list if it applies
  NI-wide or UK-wide.
- audience: "citizens", "organisations" or "both".

Return exactly one result per input item, with the same id."""


class Enriched(BaseModel):
    id: str
    summary: str
    who_affected: str
    topics: list[str] = Field(default_factory=list)
    local_areas: list[str] = Field(default_factory=list)
    audience: str = "both"


class Batch(BaseModel):
    results: list[Enriched]


def _client():
    if config.LLM_ENABLED == "off":
        return None
    try:
        import anthropic

        return anthropic.Anthropic()
    except Exception as e:  # missing credentials etc.
        if config.LLM_ENABLED == "on":
            raise
        log.info("LLM enrichment unavailable: %s", e)
        return None


def run(limit: int = 300) -> dict:
    rows = db.query(
        f"SELECT id, type, title, summary, body, extra FROM items WHERE enriched=0 AND hidden=0 "
        f"AND type IN ({','.join('?' * len(ENRICH_TYPES))}) ORDER BY first_seen_at DESC LIMIT ?",
        (*ENRICH_TYPES, limit),
    )
    if not rows:
        return {"enriched": 0}
    client = _client()
    if client is None:
        return {"enriched": 0, "skipped": len(rows), "reason": "no LLM credentials"}

    import anthropic

    done = 0
    for i in range(0, len(rows), BATCH):
        chunk = rows[i : i + BATCH]
        payload = [
            {
                "id": r["id"],
                "type": r["type"],
                "title": r["title"],
                "text": truncate(clean_text(r["body"]) or r["summary"] or "", 1800),
                "published_by": json.loads(r["extra"] or "{}").get("body_name"),
            }
            for r in chunk
        ]
        try:
            resp = client.messages.parse(
                model=config.LLM_MODEL,
                max_tokens=8000,
                system=SYSTEM,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                output_format=Batch,
            )
        except anthropic.AuthenticationError as e:
            log.warning("LLM auth failed, skipping enrichment: %s", e)
            return {"enriched": done, "skipped": len(rows) - done, "reason": "auth"}
        except (anthropic.APIStatusError, anthropic.APIConnectionError, ValueError) as e:
            log.warning("LLM batch failed: %s", e)
            continue
        if resp.stop_reason != "end_turn" or resp.parsed_output is None:
            log.warning("LLM batch unusable: %s", resp.stop_reason)
            continue
        by_id = {r.id: r for r in resp.parsed_output.results}
        with db.tx() as c:
            for r in chunk:
                e = by_id.get(r["id"])
                if not e:
                    continue
                topics = [t for t in e.topics if t in TOPICS][:3]
                extra = json.loads(r["extra"] or "{}")
                extra.update(
                    {
                        "source_summary": r["summary"],
                        "who_affected": e.who_affected,
                        "local_areas": e.local_areas,
                        "audience": e.audience,
                    }
                )
                council = next((m for m in (match(a) for a in e.local_areas) if m), None)
                c.execute(
                    "UPDATE items SET summary=?, topics=CASE WHEN ?='[]' THEN topics ELSE ? END, extra=?, enriched=1, "
                    "council_slug=coalesce(council_slug, ?) WHERE id=?",
                    (
                        truncate(e.summary, 320),
                        json.dumps(topics),
                        json.dumps(topics),
                        json.dumps(extra),
                        council.slug if council and len(e.local_areas) <= 2 else None,
                        r["id"],
                    ),
                )
                done += 1
    return {"enriched": done}
