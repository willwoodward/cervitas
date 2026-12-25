"""HTTP API (FastAPI). Read endpoints mirror the static export; write endpoints (subscribe,
events, reports, admin) need this server running somewhere."""

from __future__ import annotations

import json
import secrets
import time
from datetime import datetime
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, EmailStr, Field, field_validator

from . import config, db, digest, geo, payments, queries
from .councils import BY_SLUG
from .items import TYPES, Item, upsert

app = FastAPI(title="Cervitas NI API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


# --------------------------------------------------------------------------- read


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/stats")
def stats():
    return queries.stats()


@app.get("/api/area")
def area(postcode: str):
    a = queries.area(postcode)
    if not a:
        raise HTTPException(404, "We couldn't find that postcode. Check it and try again.")
    if not a["council"]:
        raise HTTPException(422, "That postcode doesn't seem to be in Northern Ireland.")
    return a


@app.get("/api/items")
def items(
    type: str | None = None,
    council: str | None = None,
    near: str | None = None,
    radius_km: float | None = None,
    q: str | None = None,
    topic: str | None = None,
    status: str | None = None,
    sort: str | None = None,
    scope: str | None = None,
    source: str | None = None,
    limit: int = Query(50, ge=1, le=5000),
    offset: int = Query(0, ge=0),
):
    pt = None
    if near:
        try:
            lat_s, lng_s = near.split(",")
            pt = (float(lat_s), float(lng_s))
        except ValueError:
            raise HTTPException(400, "near must be 'lat,lng'") from None
    return queries.list_items(
        type=type,
        council=council,
        near=pt,
        radius_km=radius_km,
        q=q,
        topic=topic,
        status=status,
        sort=sort,
        scope=scope,
        source=source,
        limit=limit,
        offset=offset,
    )


@app.get("/api/items/{item_id}")
def item(item_id: str):
    it = queries.get_item(item_id)
    if not it:
        raise HTTPException(404, "Not found")
    return it


@app.get("/api/map")
def map_(
    types: str | None = None,
    bbox: str | None = None,
    from_: str | None = Query(None, alias="from"),
    to: str | None = None,
):
    bb = None
    if bbox:
        try:
            parts = [float(x) for x in bbox.split(",")]
            if len(parts) != 4:
                raise ValueError
            bb = (parts[0], parts[1], parts[2], parts[3])
        except ValueError:
            raise HTTPException(400, "bbox must be 'minLng,minLat,maxLng,maxLat'") from None
    return queries.map_geojson(types, bb, from_, to)


@app.get("/api/boundaries/{kind}")
def boundaries(kind: Literal["councils", "deas", "assembly"]):
    return FileResponse(geo.boundaries_path(kind), media_type="application/geo+json")


@app.get("/api/councils")
def councils():
    return queries.councils()


@app.get("/api/bins/{slug}")
def bin_days(slug: str):
    from . import bins

    return bins.export(slug)


@app.get("/api/councils/{slug}")
def council(slug: str):
    c = queries.council(slug)
    if not c:
        raise HTTPException(404, "Unknown council")
    return c


@app.get("/api/topics")
def topic_list():
    return queries.topic_list()


@app.get("/api/sources")
def sources():
    return queries.source_list()


@app.get("/api/health")
def source_health():
    from . import health

    return health.export()


@app.get("/api/corrections")
def corrections():
    return queries.corrections()


@app.get("/api/digest/preview", response_class=HTMLResponse)
def digest_preview(postcode: str, types: str | None = None, radius_km: float = 10):
    try:
        return digest.render_for_postcode(postcode, types=types.split(",") if types else None, radius_km=radius_km)
    except ValueError as e:
        raise HTTPException(404, str(e)) from None


# --------------------------------------------------------------------------- write

_sample_log: dict[str, list[float]] = {}


def _rate_ok(key: str, limit: int, window_s: float) -> bool:
    now = time.time()
    hits = [t for t in _sample_log.get(key, []) if now - t < window_s]
    if len(hits) >= limit:
        _sample_log[key] = hits
        return False
    hits.append(now)
    _sample_log[key] = hits
    return True


class SampleIn(BaseModel):
    email: EmailStr
    postcode: str
    types: list[str] | None = None
    topics: list[str] = Field(default_factory=list)


@app.post("/api/digest/sample")
def digest_sample(body: SampleIn, request: Request):
    """Send one sample digest to an address. Nothing is stored; rate-limited per address and per IP."""
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (
        request.client.host if request.client else "?"
    )
    email = body.email.lower()
    if not _rate_ok(f"ip:{ip}", config.SAMPLE_PER_IP_PER_HOUR, 3600) or not _rate_ok(
        f"em:{email}", config.SAMPLE_PER_EMAIL_PER_DAY, 86400
    ):
        raise HTTPException(429, "You’ve asked for a few samples already. Please try again later.")
    try:
        res = digest.send_sample(email, body.postcode, types=body.types, topics=body.topics)
    except ValueError:
        raise HTTPException(422, "Please enter a Northern Ireland postcode.") from None
    except Exception as e:
        raise HTTPException(502, f"We couldn’t send the email just now. ({e.__class__.__name__})") from None
    sent_to_outbox = res["backend"] == "file"
    return {
        "ok": True,
        "backend": res["backend"],
        "subject": res["subject"],
        "message": "Sent! Check your inbox (and the spam folder, just in case)."
        if not sent_to_outbox
        else "Email sending isn’t configured on this server, so we saved it to the outbox instead.",
    }


PLAN = Literal["free", "supporter", "org"]


class SubscribeIn(BaseModel):
    email: EmailStr
    postcode: str
    types: list[str] = Field(default_factory=lambda: list(TYPES))
    topics: list[str] = Field(default_factory=list)
    frequency: Literal["weekly", "monthly", "daily"] = "weekly"  # daily = street-level alerts
    radius_km: float = Field(10, ge=0.25, le=50)
    plan: PLAN = "free"

    @field_validator("types")
    @classmethod
    def _types(cls, v: list[str]) -> list[str]:
        return [t for t in v if t in TYPES] or list(TYPES)


@app.post("/api/subscribe")
def subscribe(body: SubscribeIn):
    a = queries.area(body.postcode)
    if not a or not a["council"]:
        raise HTTPException(422, "Please enter a Northern Ireland postcode.")
    token = secrets.token_urlsafe(24)
    with db.tx() as c:
        existing = c.execute(
            "SELECT id, token, confirmed FROM subscribers WHERE email=?", (body.email.lower(),)
        ).fetchone()
        values = (
            a["postcode"],
            a["lat"],
            a["lng"],
            a["council"]["slug"],
            (a["dea"] or {}).get("name"),
            json.dumps(body.types),
            json.dumps(body.topics),
            body.frequency,
            body.radius_km,
            body.plan,
        )
        if existing and existing["confirmed"]:
            # Already confirmed: never change someone's settings from an unauthenticated form.
            # Re-send their private link instead; they can change things from there.
            token = existing["token"]
        elif existing:
            token = existing["token"]
            c.execute(
                """UPDATE subscribers SET postcode=?, lat=?, lng=?, council_slug=?, dea=?, types=?, topics=?,
                         frequency=?, radius_km=?, plan=?, active=1 WHERE id=?""",
                (*values, existing["id"]),
            )
        else:
            c.execute(
                """INSERT INTO subscribers(postcode, lat, lng, council_slug, dea, types, topics, frequency,
                         radius_km, plan, email, token, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*values, body.email.lower(), token, db.now_iso()),
            )
    digest.send_confirmation(body.email.lower(), token)
    checkout = payments.checkout_url(body.email.lower(), body.plan, token) if body.plan != "free" else None
    return {"ok": True, "message": "Check your inbox to confirm your subscription.", "checkout_url": checkout}


@app.get("/api/confirm")
def confirm(token: str):
    with db.tx() as c:
        n = c.execute("UPDATE subscribers SET confirmed=1 WHERE token=?", (token,)).rowcount
    if not n:
        raise HTTPException(404, "That link has expired or is not valid.")
    return {"ok": True}


def _subscriber(token: str):
    row = db.one("SELECT * FROM subscribers WHERE token=?", (token,))
    if not row:
        raise HTTPException(404, "That link has expired or is not valid.")
    return row


@app.get("/api/preferences")
def get_prefs(token: str):
    r = _subscriber(token)
    return {
        "email": r["email"],
        "postcode": r["postcode"],
        "types": json.loads(r["types"]),
        "topics": json.loads(r["topics"]),
        "frequency": r["frequency"],
        "radius_km": r["radius_km"],
        "plan": r["plan"],
        "active": bool(r["active"]),
        "council": BY_SLUG[r["council_slug"]].short if r["council_slug"] else None,
    }


class PrefsIn(BaseModel):
    postcode: str | None = None
    types: list[str] | None = None
    topics: list[str] | None = None
    frequency: Literal["weekly", "monthly", "daily"] | None = None
    radius_km: float | None = Field(None, ge=0.25, le=50)
    active: bool | None = None


@app.put("/api/preferences")
def put_prefs(token: str, body: PrefsIn):
    r = _subscriber(token)
    sets, vals = [], []
    if body.postcode:
        a = queries.area(body.postcode)
        if not a or not a["council"]:
            raise HTTPException(422, "Please enter a Northern Ireland postcode.")
        sets += ["postcode=?", "lat=?", "lng=?", "council_slug=?", "dea=?"]
        vals += [a["postcode"], a["lat"], a["lng"], a["council"]["slug"], (a["dea"] or {}).get("name")]
    for field in ("types", "topics"):
        v = getattr(body, field)
        if v is not None:
            sets.append(f"{field}=?")
            vals.append(json.dumps(v))
    for field in ("frequency", "radius_km"):
        v = getattr(body, field)
        if v is not None:
            sets.append(f"{field}=?")
            vals.append(v)
    if body.active is not None:
        sets.append("active=?")
        vals.append(int(body.active))
    if sets:
        with db.tx() as c:
            c.execute(f"UPDATE subscribers SET {', '.join(sets)} WHERE id=?", (*vals, r["id"]))
    return get_prefs(token)


@app.post("/api/unsubscribe")
def unsubscribe(token: str):
    _subscriber(token)
    with db.tx() as c:
        c.execute("UPDATE subscribers SET active=0 WHERE token=?", (token,))
    return {"ok": True}


@app.delete("/api/preferences")
def delete_me(token: str):
    """Right to erasure: remove the subscriber record entirely."""
    _subscriber(token)
    with db.tx() as c:
        c.execute("DELETE FROM subscribers WHERE token=?", (token,))
    return {"ok": True}


class LocationIn(BaseModel):
    lat: float
    lng: float
    label: str = ""


class EventIn(BaseModel):
    title: str = Field(min_length=4, max_length=160)
    starts_at: datetime
    ends_at: datetime | None = None
    location: LocationIn
    description: str = Field("", max_length=4000)
    contact_email: EmailStr
    organiser: str = Field(min_length=2, max_length=160)
    website: str | None = None


@app.post("/api/events")
def submit_event(body: EventIn):
    if not geo.in_ni(body.location.lat, body.location.lng):
        raise HTTPException(422, "The event location needs to be in Northern Ireland.")
    ext = secrets.token_hex(8)
    it = Item(
        source_id="community",
        external_id=ext,
        type="event",
        title=body.title,
        url=body.website or f"{config.FRONTEND_URL}/events/{ext}",
        summary=body.description[:300],
        body=body.description,
        starts_at=body.starts_at.isoformat(),
        ends_at=body.ends_at.isoformat() if body.ends_at else None,
        lat=body.location.lat,
        lng=body.location.lng,
        location_label=body.location.label,
        extra={
            "organiser": "community",
            "organiser_name": body.organiser,
            "contact_email": body.contact_email,
            "venue": body.location.label,
        },
    )
    upsert([it], hidden_by_default=True)
    return {"ok": True, "message": "Thanks! We'll check your event and add it within a day or two.", "id": it.id}


class ReportIn(BaseModel):
    item_id: str | None = None
    message: str = Field(min_length=5, max_length=4000)
    email: EmailStr | None = None


@app.post("/api/reports")
def report(body: ReportIn):
    with db.tx() as c:
        c.execute(
            "INSERT INTO reports(item_id, message, email, created_at) VALUES(?,?,?,?)",
            (body.item_id, body.message, body.email, db.now_iso()),
        )
    return {"ok": True, "message": "Thank you. We'll look into it and correct anything that's wrong."}


@app.post("/api/stripe/webhook")
async def stripe_webhook(request: Request, stripe_signature: str | None = Header(None)):
    payload = await request.body()
    return payments.handle_webhook(payload, stripe_signature)


# --------------------------------------------------------------------------- admin


def require_admin(authorization: str | None = Header(None)):
    if not config.ADMIN_TOKEN:
        raise HTTPException(503, "Admin is disabled: set CERVITAS_ADMIN_TOKEN")
    if authorization != f"Bearer {config.ADMIN_TOKEN}":
        raise HTTPException(401, "Unauthorised")


@app.get("/api/admin/queue", dependencies=[Depends(require_admin)])
def admin_queue():
    new = db.query(
        "SELECT * FROM items WHERE reviewed=0 AND hidden IN (0,1) AND type IN ('consultation','funding','event') "
        "ORDER BY first_seen_at DESC LIMIT 200"
    )
    pending_events = db.query(
        "SELECT * FROM items WHERE source_id='community' AND hidden=1 AND reviewed=0 ORDER BY first_seen_at"
    )
    reports = db.query("SELECT * FROM reports WHERE status='open' ORDER BY created_at")
    from .items import serialise

    return {
        "new_items": [serialise(r, private=True) | {"hidden": bool(r["hidden"])} for r in new],
        "pending_events": [serialise(r, with_body=True, private=True) for r in pending_events],
        "reports": [dict(r) for r in reports],
        "sources": queries.source_list(),
        "subscribers": dict(
            db.one("SELECT count(*) AS total, sum(active AND confirmed) AS active FROM subscribers") or {}
        ),
    }


class AdminItemIn(BaseModel):
    action: Literal["approve", "hide", "edit"]
    title: str | None = None
    summary: str | None = None


@app.post("/api/admin/items/{item_id}", dependencies=[Depends(require_admin)])
def admin_item(item_id: str, body: AdminItemIn):
    with db.tx() as c:
        if body.action == "approve":
            c.execute("UPDATE items SET hidden=0, reviewed=1 WHERE id=?", (item_id,))
        elif body.action == "hide":
            c.execute("UPDATE items SET hidden=1, reviewed=1 WHERE id=?", (item_id,))
        else:
            if body.title:
                c.execute("UPDATE items SET title=? WHERE id=?", (body.title, item_id))
            if body.summary:
                c.execute("UPDATE items SET summary=? WHERE id=?", (body.summary, item_id))
            c.execute("UPDATE items SET reviewed=1 WHERE id=?", (item_id,))
    return {"ok": True}


class ResolveIn(BaseModel):
    public_note: str | None = None


@app.post("/api/admin/reports/{report_id}", dependencies=[Depends(require_admin)])
def admin_resolve(report_id: int, body: ResolveIn):
    with db.tx() as c:
        c.execute(
            "UPDATE reports SET status='resolved', public_note=?, resolved_at=? WHERE id=?",
            (body.public_note, db.now_iso(), report_id),
        )
    return {"ok": True}


@app.exception_handler(ValueError)
def _value_error(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)
