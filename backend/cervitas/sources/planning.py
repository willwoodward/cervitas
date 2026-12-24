"""Planning applications from the NI Planning Portal's public register (10 of 11 councils;
Mid Ulster runs its own system)."""

from __future__ import annotations

import os
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from .. import db, geo, http
from ..councils import BY_PLANNING_PREFIX
from ..items import Item, to_iso
from .base import Source, register

API = "https://api-planningregister-planningportal.pr.tqinfra.co.uk/api/v1"
# Public tenant id the register's own web front end sends with every request.
TENANT = "cfb86436-414d-4459-9545-93eec37615a2"
WEB = "https://planningregister.planningsystemni.gov.uk"
BACKFILL_DAYS = int(os.getenv("CERVITAS_PLANNING_BACKFILL_DAYS", "45"))


def _window() -> tuple[str, str]:
    have_any = db.one("SELECT 1 FROM items WHERE source_id='planning-ni' LIMIT 1")
    days = 14 if have_any else BACKFILL_DAYS
    end = datetime.now(UTC).date() + timedelta(days=1)
    return (end - timedelta(days=days)).isoformat(), end.isoformat()


def _fetch() -> Iterable[Item]:
    date_from, date_to = _window()
    apps: list[dict] = []
    headers = {"TQ-Tenant": TENANT, "Origin": WEB, "Referer": WEB + "/"}
    for page in range(1, 200):
        data = http.get_json(
            f"{API}/applications/list",
            headers=headers,
            params={
                "DateFrom": date_from,
                "DateTo": date_to,
                "PageNumber": page,
                "PageSize": 100,
            },
        )
        batch = [a for g in data.get("groups", {}).get("items", []) for a in g.get("applications", [])]
        apps.extend(batch)
        if len(batch) < 100:
            break

    postcodes = {a["applicationId"]: geo.find_postcode(a.get("siteAddress") or "") for a in apps}
    resolved = geo.lookup_postcodes([p for p in postcodes.values() if p])

    for a in apps:
        ref = a.get("applicationReferenceNumber") or str(a["applicationId"])
        address = " ".join((a.get("siteAddress") or "").split())
        proposal = (a.get("proposalText") or "").strip()
        council = BY_PLANNING_PREFIX.get(ref[:4])
        pc = postcodes.get(a["applicationId"])
        hit = resolved.get(pc) if pc else None
        it = Item(
            source_id="planning-ni",
            external_id=str(a["applicationId"]),
            type="planning",
            title=proposal[:160] or ref,
            url=f"{WEB}/application/{a['applicationId']}",
            summary=f"{proposal} — {address}" if address else proposal,
            body=proposal,
            published_at=to_iso(a.get("dateValidated") or a.get("dateReceived"), dayfirst=False),
            status_raw=a.get("applicationStatus"),
            location_label=address,
            council_slug=council.slug if council else None,
            extra={
                "reference": ref,
                "address": address,
                "proposal": proposal,
                "application_status": a.get("applicationStatus"),
                "received": to_iso(a.get("dateReceived"), dayfirst=False),
                "decision_date": to_iso(a.get("decisionDate"), dayfirst=False),
                "decision": a.get("decisionType"),
                "application_type": _app_type(ref),
            },
        )
        if hit and hit.get("lat"):
            it.lat, it.lng = hit["lat"], hit["lng"]
        else:
            loc = geo.locate_text(address)
            if loc:
                it.lat, it.lng, _ = loc
        yield it


_TYPE_SUFFIX = {
    "F": "Full",
    "O": "Outline",
    "RM": "Reserved matters",
    "A": "Advertisement",
    "LBC": "Listed building consent",
    "DC": "Discharge of condition",
    "NMC": "Non-material change",
    "LDE": "Certificate of lawful use (existing)",
    "LDP": "Certificate of lawful development (proposed)",
    "DCA": "Demolition in conservation area",
    "TPO": "Tree preservation",
    "PAD": "Pre-application discussion",
    "PAN": "Proposal of application notice",
    "MM": "Major",
    "S54": "Variation of conditions",
}


def _app_type(ref: str) -> str | None:
    suffix = ref.rsplit("/", 1)[-1] if "/" in ref else ""
    return _TYPE_SUFFIX.get(suffix, suffix or None)


register(Source("planning-ni", "NI Planning Portal", WEB, "planning", _fetch, every_hours=12, group="planning"))
