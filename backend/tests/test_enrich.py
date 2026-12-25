"""The LLM pass, with a fake model: planning gets a plain-English title and keeps its official wording;
other types keep their titles; unchanged items aren't sent again."""

import json

from cervitas import db, enrich
from cervitas.items import Item, upsert

PROPOSAL = "Proposed extension and alterations to existing dwelling (Additional Drawing Recieved)"


def _items():
    return [
        Item(
            source_id="test-planning",
            external_id="LA11/2026/0001/F",
            type="planning",
            title=PROPOSAL,
            url="https://example.org/p/1",
            body=PROPOSAL,
            extra={"reference": "LA11/2026/0001/F", "address": "1 Test Road, Strabane, BT82 0AA", "proposal": PROPOSAL},
            no_geocode=True,
        ),
        Item(
            source_id="test-consult",
            external_id="c1",
            type="consultation",
            title="Consultation on the future of test services",
            url="https://example.org/c/1",
            body="We want your views on test services.",
            no_geocode=True,
        ),
    ]


def _fake(sent: list):
    def ask(_client, text: str):
        batch = json.loads(text)
        sent.extend(batch)
        return enrich.Batch(
            results=[
                enrich.Enriched(
                    id=b["id"],
                    summary=f"Plain summary for {b['type']}.",
                    who_affected="Neighbours on Test Road",
                    topics=["planning"],
                    short_title="House extension on Test Road, Strabane" if b["type"] == "planning" else "Ignored",
                )
                for b in batch
            ]
        )

    return ask


def test_planning_titles_and_no_repeat_calls(monkeypatch):
    upsert(_items())
    sent: list = []
    monkeypatch.setattr(enrich, "_client", lambda: object())
    monkeypatch.setattr(enrich, "_ask_openai", _fake(sent))
    monkeypatch.setattr(enrich, "_ask_anthropic", _fake(sent))

    enrich.run(limit=100)
    rows = {r["type"]: r for r in db.query("SELECT * FROM items WHERE source_id LIKE 'test-%'")}

    plan = rows["planning"]
    assert plan["title"] == "House extension on Test Road, Strabane"
    ex = json.loads(plan["extra"])
    assert ex["source_title"] == PROPOSAL and ex["proposal"] == PROPOSAL
    assert next(b for b in sent if b["id"] == plan["id"])["address"] == "1 Test Road, Strabane, BT82 0AA"
    # both wordings stay searchable
    for word in ("Strabane", "Recieved"):  # one only in the new title, one only in the official wording
        assert db.query("SELECT id FROM items_fts WHERE items_fts MATCH ? AND id=?", (f"title:{word}", plan["id"]))

    assert rows["consultation"]["title"] == "Consultation on the future of test services"

    # The next day's scrape brings the same items: nothing is sent to the model again,
    # and the plain-English title survives.
    sent.clear()
    upsert(_items())
    enrich.run(limit=100)
    assert not [b for b in sent if b["id"] in (plan["id"], rows["consultation"]["id"])]
    again = db.query("SELECT title FROM items WHERE id=?", (plan["id"],))[0]
    assert again["title"] == "House extension on Test Road, Strabane"
