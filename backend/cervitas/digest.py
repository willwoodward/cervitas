"""The weekly/monthly email digest: choose what matters for one person, render, send.

Sending backends (CERVITAS_EMAIL_BACKEND):
  file    write .eml and .html files to data/outbox (default when nothing is configured)
  smtp    any SMTP server (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD)
  resend  Resend's HTTP API (RESEND_API_KEY); good for a demo, free tier is generous
  auto    resend if RESEND_API_KEY is set, else smtp if SMTP_HOST is set, else file
"""

from __future__ import annotations

import json
import logging
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from pathlib import Path
from typing import Any

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config, db, queries
from .councils import BY_SLUG
from .items import TYPES

log = logging.getLogger("cervitas.digest")
env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape())
PER_SECTION = 3
LOCAL_TZ = "Europe/London"


def _local(iso: str) -> datetime:
    from zoneinfo import ZoneInfo

    return datetime.fromisoformat(iso).astimezone(ZoneInfo(LOCAL_TZ))


def _has_time(iso: str) -> bool:
    d = datetime.fromisoformat(iso)
    return (d.hour, d.minute) not in ((0, 0), (23, 59))


def fmt_date(iso: str | None, *, weekday: bool = False, time: bool = False, year: bool | None = None) -> str:
    if not iso:
        return ""
    d = _local(iso)
    s = f"{d:%A} " if weekday else ""
    s += f"{d.day} {d:%B}"
    if year or (year is None and d.year != datetime.now(UTC).year):
        s += f" {d.year}"
    if time and _has_time(iso):
        s += ", " + d.strftime("%-I.%M%p").lower().replace(".00", "")
    return s


def closes_text(iso: str | None) -> str:
    if not iso:
        return ""
    days = (_local(iso).date() - datetime.now(UTC).date()).days
    if days < 0:
        return "Closed."
    if days == 0:
        return "Closes today."
    if days == 1:
        return "Closes tomorrow."
    return f"Closes {fmt_date(iso)}."


def _range(a: str | None, b: str | None) -> str:
    if a and b:
        da, dbb = _local(a), _local(b)
        if da.date() == dbb.date():
            return fmt_date(a)
        if (da.year, da.month) == (dbb.year, dbb.month):
            return f"{da.day} to {fmt_date(b)}"
        return f"{fmt_date(a)} to {fmt_date(b)}"
    return fmt_date(a or b)


def build(
    *,
    lat: float,
    lng: float,
    council: str | None,
    types: list[str],
    topics: list[str],
    radius_km: float = 10,
    period_days: int = 7,
) -> dict[str, Any]:
    """Pick the items for one digest and shape them for the template."""
    now = datetime.now(UTC)
    since = (now - timedelta(days=period_days)).isoformat()
    ahead = (now + timedelta(days=max(period_days * 2, 14))).isoformat()
    soon = (now + timedelta(days=10)).isoformat()
    fe = config.FRONTEND_URL
    sections: list[dict[str, Any]] = []
    shown: set[str] = set()

    def link(i: dict) -> str:
        return f"{fe}/item/{i['id']}"

    def add(kind: str, label: str, rows: list[dict], href: str, all_label: str, note: str = "") -> None:
        if rows and kind in types:
            sections.append(
                {
                    "kind": kind,
                    "label": label,
                    "items": rows[:PER_SECTION],
                    "more": max(len(rows) - PER_SECTION, 0),
                    "href": f"{fe}{href}",
                    "all": all_label,
                    "note": note,
                }
            )

    # Have your say
    cons = [
        c
        for c in queries.list_items(type="consultation", status="open", limit=500)["items"]
        if c["extra"].get("scope") != "uk" and (c["council"] is None or c["council"]["slug"] == council)
    ]
    cons.sort(
        key=lambda c: (
            not (c["council"] and c["council"]["slug"] == council),
            (c["published_at"] or "") < since,
            c["closes_at"] or "9",
        )
    )
    rows = []
    for c in cons:
        body = c["extra"].get("body_name") or c["source"]["name"]
        urgent = bool(c["closes_at"] and c["closes_at"] <= soon)
        rows.append(
            {
                "title": c["title"],
                "url": link(c),
                "line": f"{body}.",
                "strong": closes_text(c["closes_at"]) if urgent else "",
                "_closes": c["closes_at"],
                "_id": c["id"],
            }
        )
        if not urgent and c["closes_at"]:
            rows[-1]["line"] += f" {closes_text(c['closes_at'])}"
    add("consultation", "Have your say", rows, "/consultations", "See all consultations")
    shown.update(r["_id"] for r in rows[:PER_SECTION])

    # Interest-based: topic matches from consultations + funding, not already shown
    if topics:
        picks = []
        for c in cons:
            hit = set(c["topics"]) & set(topics)
            if c["id"] not in shown and hit:
                picks.append(
                    {
                        "title": c["title"],
                        "url": link(c),
                        "line": f"Because you chose {sorted(hit)[0].replace('_', ' ')}. {closes_text(c['closes_at'])}",
                    }
                )
        if picks:
            sections.append(
                {
                    "kind": "consultation",
                    "label": "You might be interested in",
                    "items": picks[:2],
                    "more": 0,
                    "href": f"{fe}/consultations",
                    "all": "See all consultations",
                    "note": "",
                }
            )

    near = (lat, lng)
    plan = [
        p
        for p in queries.list_items(type="planning", near=near, radius_km=radius_km, sort="distance", limit=500)[
            "items"
        ]
        if (p["published_at"] or "") >= since
    ]
    add(
        "planning",
        "Planning near you",
        [
            {
                "title": p["extra"].get("proposal") or p["title"],
                "url": link(p),
                "line": f"{p['extra'].get('address') or ''}{'. ' if p['extra'].get('address') else ''}{p['distance_km']:.1f} km from you.",
            }
            for p in plan
        ],
        f"/map?types=planning&near={lat},{lng}",
        "See all planning",
        note=f"{len(plan)} new application{'s' if len(plan) != 1 else ''} within {radius_km:g} km this week."
        if len(plan) > PER_SECTION
        else "",
    )

    roads = [
        r
        for r in queries.list_items(type="roadworks", near=near, radius_km=radius_km * 1.5, limit=500)["items"]
        if r["status"] in ("current", "upcoming") and (r["starts_at"] or "") <= ahead
    ]
    roads.sort(key=lambda r: (not r["extra"].get("closure"), r["distance_km"]))
    add(
        "roadworks",
        "Roadworks",
        [
            {
                "title": r["title"],
                "url": link(r),
                "line": " ".join(
                    x
                    for x in [
                        (
                            f"Until {fmt_date(r['ends_at'])}."
                            if r["status"] == "current" and r["ends_at"]
                            else f"{_range(r['starts_at'], r['ends_at'])}."
                        ),
                        (f"{r['extra']['reason']}." if r["extra"].get("reason") else ""),
                        (f"Diversion: {r['extra']['diversion'][:140]}" if r["extra"].get("diversion") else ""),
                    ]
                    if x
                ),
            }
            for r in roads
        ],
        f"/map?types=roadworks&near={lat},{lng}",
        "See all roadworks",
    )

    ev = queries.list_items(type="event", near=near, radius_km=max(radius_km * 2, 15), sort="soonest", limit=200)[
        "items"
    ]
    if council:  # many listings have no exact location: include the council's own, unlocated ones
        seen_ev = {e["id"] for e in ev}
        ev += [
            e
            for e in queries.list_items(type="event", council=council, sort="soonest", limit=200)["items"]
            if e["id"] not in seen_ev and not e["location"]
        ]
    ev = [e for e in ev if e["status"] in ("upcoming", "current") and (e["starts_at"] or "") <= ahead]
    ev.sort(key=lambda e: (e["extra"].get("organiser") == "community", e["starts_at"] or ""))
    add(
        "event",
        "Upcoming events",
        [
            {
                "title": e["title"],
                "url": link(e),
                "group": "Run by the community" if e["extra"].get("organiser") == "community" else "What’s on locally",
                "line": ". ".join(
                    x
                    for x in [
                        fmt_date(e["starts_at"], weekday=True, time=True)
                        if e["status"] == "upcoming"
                        else (f"On until {fmt_date(e['ends_at'])}" if e["ends_at"] else "On now"),
                        e["extra"].get("venue") or (e["location"] or {}).get("label"),
                    ]
                    if x
                )
                + ".",
            }
            for e in ev
        ],
        f"/map?types=event&near={lat},{lng}",
        "See all events",
    )

    if council:
        meets = queries.list_items(type="council_meeting", council=council, limit=300)["items"]
        up = sorted(
            [m for m in meets if m["status"] == "upcoming" and (m["starts_at"] or "") <= ahead],
            key=lambda m: m["starts_at"],
        )
        done = sorted(
            [m for m in meets if m["status"] in ("past", "current") and (m["starts_at"] or "") >= since],
            key=lambda m: m["starts_at"],
            reverse=True,
        )

        def docs(m: dict) -> list[dict]:
            ex = m["extra"]
            return [
                {"label": lbl, "url": ex[k]}
                for k, lbl in (("agenda_url", "Agenda"), ("minutes_url", "Minutes"), ("audio_url", "Audio"))
                if ex.get(k)
            ]

        rows = [
            {
                "title": m["title"].removesuffix(" meeting"),
                "url": link(m),
                "group": "Coming up",
                "line": f"{fmt_date(m['starts_at'], weekday=True, time=True)}."
                + (f" {m['location']['label']}." if m["location"] else ""),
                "links": docs(m),
            }
            for m in up[:3]
        ]
        rows += [
            {
                "title": m["title"].removesuffix(" meeting"),
                "url": link(m),
                "group": "Already happened",
                "line": f"{fmt_date(m['starts_at'], weekday=True)}.",
                "links": docs(m),
            }
            for m in done[:2]
        ]
        if rows and "council_meeting" in types:
            sections.append(
                {
                    "kind": "council_meeting",
                    "label": "Council meetings",
                    "items": rows,
                    "more": 0,
                    "href": f"{fe}/councils/{council}",
                    "all": "See all meetings",
                    "note": "",
                }
            )

    fund = [
        f
        for f in queries.list_items(type="funding", status="open", limit=500)["items"]
        if f["extra"].get("kind") != "portal"
        and (f["council"] is None or f["council"]["slug"] == council)
        and ((f["published_at"] or "") >= since or (f["closes_at"] and f["closes_at"] <= ahead))
    ]

    def money(f: dict) -> str:
        lo, hi = f["extra"].get("amount_min"), f["extra"].get("amount_max")
        if lo and hi and lo != hi:
            return f"£{lo:,} to £{hi:,}"
        return f"Up to £{hi:,}" if hi else ""

    add(
        "funding",
        "Funding you could apply for",
        [
            {
                "title": f["title"],
                "url": link(f),
                "line": " ".join(
                    x
                    for x in [
                        f"{money(f)} from {f['extra'].get('funder') or f['source']['name']}."
                        if money(f)
                        else f"From {f['extra'].get('funder') or f['source']['name']}.",
                        f"Apply by {fmt_date(f['closes_at'])}." if f["closes_at"] else "",
                    ]
                    if x
                ),
            }
            for f in fund
        ],
        "/funding",
        "See all funding",
    )

    # Intro sentence: the most urgent thing
    urgent = [
        r
        for r in (sections[0]["items"] if sections and sections[0]["kind"] == "consultation" else [])
        if r.get("strong")
    ]
    if urgent:
        intro = (
            f"{fmt_date(now.isoformat(), weekday=True)}. Closing soon: “{urgent[0]['title']}”. {urgent[0]['strong']}"
        )
    else:
        intro = f"{fmt_date(now.isoformat(), weekday=True)}. Here’s what changed near you this week."
    count = sum(len(s["items"]) for s in sections)
    for s in sections:
        for it in s["items"]:
            for k in [k for k in it if k.startswith("_")]:
                it.pop(k)
    return {
        "sections": sections,
        "item_count": count,
        "intro": intro,
        "preheader": f"{count} things happening in and around your area this week.",
    }


# --------------------------------------------------------------------------- street-level alerts

ALERT_TYPES = ("planning", "roadworks", "event")  # things that happen at a place; NI-wide notices stay weekly


def _km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    from .geo import haversine_km

    return haversine_km(lat1, lng1, lat2, lng2)


def build_alerts(*, lat: float, lng: float, types: list[str], radius_km: float, since: str) -> dict[str, Any]:
    """Street-level alerts: only what's new (first seen after `since`) within `radius_km` of the postcode, for
    place-based types. Items placed only at a town centre (planned roadworks) are left out: too vague for a
    street. An empty result means no email."""
    fe = config.FRONTEND_URL
    wanted = [t for t in types if t in ALERT_TYPES] or list(ALERT_TYPES)
    # A rough bounding box first, then the exact distance.
    dlat, dlng = radius_km / 111.0, radius_km / 68.0
    rows = db.query(
        f"SELECT id, type, title, extra, starts_at, ends_at, lat, lng, location_label FROM items "
        f"WHERE hidden=0 AND type IN ({','.join('?' * len(wanted))}) AND first_seen_at > ? AND lat IS NOT NULL "
        "AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?",
        (*wanted, since, lat - dlat, lat + dlat, lng - dlng, lng + dlng),
    )
    labels = {"planning": "New planning applications", "roadworks": "New roadworks", "event": "New events"}
    sections: list[dict[str, Any]] = []
    for kind in wanted:
        found = []
        for r in rows:
            extra = json.loads(r["extra"] or "{}")
            if r["type"] != kind or extra.get("approx_location"):
                continue
            d = _km(lat, lng, r["lat"], r["lng"])
            if d > radius_km:
                continue
            what = r["title"] if len(r["title"]) <= 160 else r["title"][:157].rstrip() + "…"  # short title if enriched
            where = extra.get("address") or extra.get("venue") or r["location_label"] or ""
            when = _range(r["starts_at"], r["ends_at"]) if kind != "planning" else ""
            line = ". ".join(x for x in (where, when, f"{d * 1000:.0f} m away" if d < 1 else f"{d:.1f} km away") if x)
            found.append((d, {"title": what, "url": f"{fe}/item/{r['id']}", "line": line + "."}))
        found.sort(key=lambda x: x[0])
        if found:
            items = [f for _, f in found]
            sections.append(
                {
                    "kind": kind,
                    "label": labels[kind],
                    "items": items[:6],
                    "more": max(len(items) - 6, 0),
                    "href": f"{fe}/map?types={kind}&near={lat},{lng}",
                    "all": "See them on the map",
                    "note": "",
                }
            )
    count = sum(len(s["items"]) + s["more"] for s in sections)
    near = f"{radius_km * 1000:.0f} m" if radius_km < 1 else f"{radius_km:g} km"
    return {
        "sections": sections,
        "item_count": count,
        "intro": f"{fmt_date(datetime.now(UTC).isoformat(), weekday=True)}. New since we last wrote, within {near} of you.",
        "preheader": f"{count} new thing{'s' if count != 1 else ''} within {near} of your postcode.",
        "radius_label": near,
    }


def render(
    ctx: dict,
    *,
    place: str,
    postcode: str,
    token: str = "",
    lat: float | None = None,
    lng: float | None = None,
    cadence: str = "weekly",
    sample: bool = False,
    subject: str | None = None,
    heading: str | None = None,
) -> tuple[str, str]:
    subject = subject or f"Your {cadence} Cervitas summary for {place}"
    html = env.get_template("email/digest.html").render(
        **ctx,
        subject=subject,
        heading=heading,
        place=place,
        postcode=postcode,
        token=token,
        cadence=cadence,
        sample=sample,
        frontend=config.FRONTEND_URL,
        assets=config.EMAIL_ASSET_URL,
        postal_address=config.POSTAL_ADDRESS,
        corrections=queries.corrections()[:2],
        map_url=f"{config.FRONTEND_URL}/map?near={lat},{lng}" if lat is not None else f"{config.FRONTEND_URL}/map",
    )
    return subject, html


def text_version(ctx: dict, subject: str) -> str:
    out = [subject, "", ctx["intro"], ""]
    for s in ctx["sections"]:
        out.append(s["label"].upper())
        for i in s["items"]:
            out.append(f"- {i['title']}\n  {i['line']} {i.get('strong', '')}\n  {i['url']}")
        out.append("")
    out.append(f"Change what you get: {config.FRONTEND_URL}/preferences")
    return "\n".join(out)


def for_postcode(
    postcode: str,
    *,
    types: list[str] | None = None,
    topics: list[str] | None = None,
    radius_km: float = 10,
    sample: bool = False,
) -> tuple[str, str, str, dict]:
    a = queries.area(postcode)
    if not a or not a["council"]:
        raise ValueError("Unknown or non-NI postcode")
    ctx = build(
        lat=a["lat"],
        lng=a["lng"],
        council=a["council"]["slug"],
        types=types or list(TYPES),
        topics=topics or [],
        radius_km=radius_km,
    )
    place = a["place_name"] or a["council"]["name"]
    subject, html = render(
        ctx, place=place, postcode=a["postcode"], lat=a["lat"], lng=a["lng"], sample=sample, token="preview"
    )
    return subject, html, text_version(ctx, subject), ctx


def alerts_for_postcode(postcode: str, radius_km: float = 1, days: int = 7) -> tuple[str, str, dict]:
    """Preview a street-alert email: what's new within `radius_km` over the last `days` days."""
    a = queries.area(postcode)
    if not a:
        raise ValueError("Unknown or non-NI postcode")
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    ctx = build_alerts(lat=a["lat"], lng=a["lng"], types=list(ALERT_TYPES), radius_km=radius_km, since=since)
    subject, html = render(
        ctx,
        place=a["place_name"] or postcode,
        postcode=a["postcode"],
        lat=a["lat"],
        lng=a["lng"],
        cadence="daily",
        token="preview",
        subject=f"New near {a['postcode']}: {ctx['item_count']} within {ctx['radius_label']}",
        heading=f"New within {ctx['radius_label']} of {a['postcode']}",
    )
    return subject, html, ctx


def render_for_postcode(postcode: str, types: list[str] | None = None, radius_km: float = 10) -> str:
    return for_postcode(postcode, types=types, radius_km=radius_km)[1]


# --------------------------------------------------------------------------- sending


def backend() -> str:
    b = config.EMAIL_BACKEND
    if b == "auto":
        return "resend" if config.RESEND_API_KEY else "smtp" if config.SMTP_HOST else "file"
    return b


def send(to: str, subject: str, html: str, text: str) -> str:
    b = backend()
    if b == "resend":
        r = httpx.post(
            "https://api.resend.com/emails",
            timeout=30,
            headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
            json={"from": config.EMAIL_FROM, "to": [to], "subject": subject, "html": html, "text": text},
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Resend error {r.status_code}: {r.text[:200]}")
        return "resend"
    msg = EmailMessage()
    name, addr = parseaddr(config.EMAIL_FROM)
    msg["From"], msg["To"], msg["Subject"] = formataddr((name, addr)), to, subject
    msg["Message-ID"] = make_msgid(domain=addr.split("@")[-1] if "@" in addr else None)
    msg["List-Unsubscribe"] = f"<{config.FRONTEND_URL}/preferences>"
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if b == "smtp":
        ctx = ssl.create_default_context()
        if config.SMTP_SSL:
            with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=30, context=ctx) as s:
                if config.SMTP_USER:
                    s.login(config.SMTP_USER, config.SMTP_PASSWORD)
                s.send_message(msg)
        else:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as s:
                s.starttls(context=ctx)
                if config.SMTP_USER:
                    s.login(config.SMTP_USER, config.SMTP_PASSWORD)
                s.send_message(msg)
        return "smtp"
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    safe = "".join(ch if ch.isalnum() else "_" for ch in to)
    (config.OUTBOX_DIR / f"{stamp}_{safe}.eml").write_bytes(bytes(msg))
    (config.OUTBOX_DIR / f"{stamp}_{safe}.html").write_text(html, encoding="utf-8")
    return "file"


def send_confirmation(email: str, token: str) -> None:
    url = f"{config.FRONTEND_URL}/confirm?token={token}"
    html = env.get_template("email/confirm.html").render(
        url=url, frontend=config.FRONTEND_URL, assets=config.EMAIL_ASSET_URL
    )
    try:
        send(email, "Confirm your Cervitas NI summary", html, f"Confirm your subscription: {url}")
    except Exception as e:
        log.warning("confirmation email failed: %s", e)


def send_sample(email: str, postcode: str, types: list[str] | None = None, topics: list[str] | None = None) -> dict:
    """Send one sample digest for a postcode. Doesn't subscribe anyone or store the address."""
    subject, html, text, ctx = for_postcode(postcode, types=types, topics=topics, sample=True)
    via = send(email, subject, html, text)
    return {"ok": True, "backend": via, "subject": subject, "items": ctx["item_count"]}


def send_due(frequency: str = "weekly", dry_run: bool = False) -> dict:
    """Send everyone on this schedule. "daily" is street-level alerts: only new things within the subscriber's
    radius since their last email, and no email at all on days with nothing new."""
    period = {"weekly": 7, "monthly": 31, "daily": 1}[frequency]
    subs = db.query("SELECT * FROM subscribers WHERE active=1 AND confirmed=1 AND frequency=?", (frequency,))
    sent = skipped = failed = 0
    for s in subs:
        council = BY_SLUG[s["council_slug"]].short if s["council_slug"] else "your area"
        place = s["dea"] or council
        if frequency == "daily":
            since = s["last_sent_at"] or (datetime.now(UTC) - timedelta(days=1)).replace(microsecond=0).isoformat()
            ctx = build_alerts(
                lat=s["lat"],
                lng=s["lng"],
                types=json.loads(s["types"]) or list(ALERT_TYPES),
                radius_km=s["radius_km"],
                since=since,
            )
        else:
            ctx = build(
                lat=s["lat"],
                lng=s["lng"],
                council=s["council_slug"],
                types=json.loads(s["types"]) or list(TYPES),
                topics=json.loads(s["topics"]),
                radius_km=s["radius_km"],
                period_days=period,
            )
        if not ctx["item_count"]:
            skipped += 1
            continue
        alert = frequency == "daily"
        subject, html = render(
            ctx,
            place=place,
            postcode=s["postcode"],
            token=s["token"],
            lat=s["lat"],
            lng=s["lng"],
            cadence=frequency,
            subject=f"New near {s['postcode']}: {ctx['item_count']} within {ctx['radius_label']}" if alert else None,
            heading=f"New within {ctx['radius_label']} of {s['postcode']}" if alert else None,
        )
        if dry_run:
            sent += 1
            continue
        try:
            via = send(s["email"], subject, html, text_version(ctx, subject))
        except Exception as e:
            log.warning("send failed for subscriber %s: %s", s["id"], e)
            failed += 1
            continue
        with db.tx() as c:
            c.execute("UPDATE subscribers SET last_sent_at=? WHERE id=?", (db.now_iso(), s["id"]))
            c.execute(
                "INSERT INTO sends(subscriber_id, sent_at, subject, item_count, backend) VALUES(?,?,?,?,?)",
                (s["id"], db.now_iso(), subject, ctx["item_count"], via),
            )
        sent += 1
    return {
        "sent": sent,
        "skipped_empty": skipped,
        "failed": failed,
        "subscribers": len(subs),
        "dry_run": dry_run,
        "backend": backend(),
    }
