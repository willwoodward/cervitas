"""Street-level alerts: only new things, only within the radius, only place-based types, never vague ones."""

import time
from datetime import UTC, datetime, timedelta

from cervitas import db, digest
from cervitas.items import Item, upsert

HOME = (54.5110, -6.0450)  # a point in Lisburn


def _item(ext: str, kind: str, lat: float, lng: float, **extra) -> Item:
    return Item(
        source_id="test-alerts",
        external_id=ext,
        type=kind,
        title=f"{kind} {ext}",
        url=f"https://example.org/{ext}",
        lat=lat,
        lng=lng,
        extra=extra,
    )


def test_alerts_pick_new_nearby_place_items():
    with db.tx() as c:
        c.execute("DELETE FROM items WHERE source_id='test-alerts'")
    since = (datetime.now(UTC) - timedelta(minutes=5)).replace(microsecond=0).isoformat()
    upsert(
        [
            _item("near", "planning", HOME[0] + 0.002, HOME[1]),  # about 220 m
            _item("far", "planning", HOME[0] + 0.05, HOME[1]),  # about 5.5 km
            _item("vague", "roadworks", HOME[0], HOME[1] + 0.001, approx_location=True),
            _item("works", "roadworks", HOME[0], HOME[1] + 0.003),  # about 190 m
            _item("talk", "consultation", HOME[0], HOME[1]),  # NI-wide notices stay in the weekly email
        ]
    )
    ctx = digest.build_alerts(lat=HOME[0], lng=HOME[1], types=["planning", "roadworks"], radius_km=0.5, since=since)
    titles = [i["title"] for s in ctx["sections"] for i in s["items"]]
    assert titles == ["planning near", "roadworks works"]
    assert ctx["item_count"] == 2 and ctx["radius_label"] == "500 m"
    assert "220 m away" in ctx["sections"][0]["items"][0]["line"] or "m away" in ctx["sections"][0]["items"][0]["line"]

    later = (datetime.now(UTC) + timedelta(seconds=1)).replace(microsecond=0).isoformat()
    assert digest.build_alerts(lat=HOME[0], lng=HOME[1], types=[], radius_km=0.5, since=later)["item_count"] == 0, (
        "nothing new since the last email means no email"
    )
    with db.tx() as c:
        c.execute("DELETE FROM items WHERE source_id='test-alerts'")


def test_daily_send_skips_empty_and_sends_new(monkeypatch):
    sent = []
    monkeypatch.setattr(digest, "send", lambda to, subject, html, text: sent.append((to, subject)) or "test")
    with db.tx() as c:
        c.execute("DELETE FROM items WHERE source_id='test-alerts'")
        c.execute("DELETE FROM subscribers WHERE email='alerts@example.org'")
        c.execute(
            "INSERT INTO subscribers(email, postcode, lat, lng, council_slug, types, frequency, radius_km, token, "
            "confirmed, active, created_at, last_sent_at) VALUES(?,?,?,?,?,?,?,?,?,1,1,?,?)",
            (
                "alerts@example.org",
                "BT28 1AA",
                HOME[0],
                HOME[1],
                "lisburn-castlereagh",
                '["planning"]',
                "daily",
                1,
                "tok-alerts",
                db.now_iso(),
                db.now_iso(),
            ),
        )
    assert digest.send_due("daily")["skipped_empty"] >= 1 and not sent
    time.sleep(1.1)  # timestamps are kept to the second
    upsert([_item("new", "planning", HOME[0] + 0.001, HOME[1])])
    time.sleep(1.1)
    r = digest.send_due("daily")
    assert r["sent"] == 1 and sent and sent[0][1].startswith("New near BT28 1AA: 1 within 1 km")
    time.sleep(1.1)
    assert digest.send_due("daily")["sent"] == 0, "the same thing is never sent twice"
    with db.tx() as c:
        c.execute("DELETE FROM items WHERE source_id='test-alerts'")
        c.execute("DELETE FROM subscribers WHERE email='alerts@example.org'")


def test_subscribe_accepts_street_alerts():
    import pytest
    from pydantic import ValidationError

    from cervitas.api import SubscribeIn

    s = SubscribeIn(email="a@example.org", postcode="BT28 1AA", frequency="daily", radius_km=0.5)
    assert s.frequency == "daily" and s.radius_km == 0.5
    with pytest.raises(ValidationError):
        SubscribeIn(email="a@example.org", postcode="BT28 1AA", radius_km=0.1)
