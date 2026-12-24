"""Community-submitted events (the "wee rake"). These arrive through POST /api/events and
sit hidden until an editor approves them; nothing is scraped here."""

from __future__ import annotations

from .base import Source, register

register(
    Source(
        "community",
        "Community submission",
        "",
        "event",
        lambda: [],
        every_hours=10**6,
        group="community",
        hidden_by_default=True,
    )
)
