"""Optional Stripe Checkout for paid plans (supporter / organisation). Disabled unless
STRIPE_SECRET_KEY and the price ids are set; the free plan never touches Stripe."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time

import httpx

from . import config, db

log = logging.getLogger("cervitas.payments")


def _price(plan: str) -> str | None:
    return {"org": config.STRIPE_PRICE_ORG, "supporter": config.STRIPE_PRICE_SUPPORTER}.get(plan) or None


def checkout_url(email: str, plan: str, token: str) -> str | None:
    price = _price(plan)
    if not (config.STRIPE_SECRET_KEY and price):
        return None
    r = httpx.post(
        "https://api.stripe.com/v1/checkout/sessions",
        auth=(config.STRIPE_SECRET_KEY, ""),
        data={
            "mode": "subscription",
            "customer_email": email,
            "line_items[0][price]": price,
            "line_items[0][quantity]": "1",
            "client_reference_id": token,
            "success_url": f"{config.FRONTEND_URL}/subscribe/done?paid=1",
            "cancel_url": f"{config.FRONTEND_URL}/subscribe?cancelled=1",
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["url"]


def _verify(payload: bytes, header: str | None) -> bool:
    if not (config.STRIPE_WEBHOOK_SECRET and header):
        return False
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    ts, sig = parts.get("t"), parts.get("v1")
    if not ts or not sig or abs(time.time() - int(ts)) > 300:
        return False
    expected = hmac.new(config.STRIPE_WEBHOOK_SECRET.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


def handle_webhook(payload: bytes, signature: str | None) -> dict:
    if not _verify(payload, signature):
        return {"ok": False, "error": "bad signature"}
    event = json.loads(payload)
    obj = event.get("data", {}).get("object", {})
    with db.tx() as c:
        if event.get("type") == "checkout.session.completed":
            c.execute(
                "UPDATE subscribers SET plan_status='active', stripe_customer=? WHERE token=?",
                (obj.get("customer"), obj.get("client_reference_id")),
            )
        elif event.get("type") in ("customer.subscription.deleted", "invoice.payment_failed"):
            c.execute("UPDATE subscribers SET plan_status='lapsed' WHERE stripe_customer=?", (obj.get("customer"),))
    return {"ok": True}
