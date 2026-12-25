"""Planning applications: the NI Planning Portal's public register (10 of 11 councils), and Mid Ulster's
own weekly "applications validated" lists."""

from __future__ import annotations

import html
import io
import os
import re
import zipfile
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


# --------------------------------------------------------------------------- Mid Ulster (its own weekly lists)

MU_BASE = "https://www.midulstercouncil.org"
MU_LIST = f"{MU_BASE}/planning/applications-received"
MU_SEARCH = f"{MU_BASE}/planning/search,-view-and-comment-on-planning-applications"
_MONTH_NAMES = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]


def _mu_week(href: str) -> tuple[int, int, int]:
    """Sort key from a file name like "Applications-validated-14-18-December-2026.docx.aspx" (the week's end)."""
    m = re.search(r"-(\d{1,2})-([A-Za-z]+)-(\d{2,4})\.docx", href)
    if not m:
        return (0, 0, 0)
    month = next((i + 1 for i, n in enumerate(_MONTH_NAMES) if m.group(2).lower().startswith(n[:3])), 0)
    year = int(m.group(3))
    return (year + 2000 if year < 100 else year, month, int(m.group(1)))


def parse_mu_docx(data: bytes) -> list[dict]:
    """Rows of a weekly "Applications validated" Word table. Agent names and addresses are left out."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    xml = re.sub(r"<w:(?:br|cr)\s*/>", "<w:t>, </w:t>", xml)  # line breaks inside a cell
    rows = []
    for tr in re.findall(r"(?s)<w:tr[ >].*?</w:tr>", xml):
        cells = []
        for tc in re.findall(r"(?s)<w:tc>.*?</w:tc>", tr):
            paras = [
                "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in re.findall(r"(?s)<w:p[ >].*?</w:p>", tc)
            ]
            text = ", ".join(" ".join(html.unescape(p).split()) for p in paras if p.strip())
            cells.append(re.sub(r"\s*,(\s*,)+", ",", text).strip(" ,"))
        if len(cells) >= 3 and re.match(r"LA09/\d{4}/\d+", cells[0]):
            rows.append({"reference": cells[0], "proposal": cells[1], "address": cells[2]})
    return rows


def _fetch_mid_ulster(weeks: int = 2) -> Iterable[Item]:
    page = http.get(MU_LIST).text
    links = sorted(
        set(re.findall(r'href="(/getmedia/[^"]+Applications-validated[^"]+\.docx\.aspx)"', page)), key=_mu_week
    )
    for href in links[-weeks:]:
        y, m, d = _mu_week(href)
        week_end = to_iso(datetime(y, m, d, tzinfo=UTC)) if y else None
        for row in parse_mu_docx(http.get(MU_BASE + href).content):
            ref, address, proposal = row["reference"], row["address"], row["proposal"]
            it = Item(
                source_id="planning-mid-ulster",
                external_id=ref,
                type="planning",
                title=proposal[:160] or ref,
                url=MU_SEARCH,
                summary=f"{proposal} — {address}" if address else proposal,
                body=proposal,
                published_at=week_end,
                status_raw="Received",
                location_label=address,
                council_slug="mid-ulster",
                extra={
                    "reference": ref,
                    "address": address,
                    "proposal": proposal,
                    "application_status": "Received",
                    "received": week_end,
                    "application_type": _app_type(ref),
                    "list_url": MU_BASE + href,
                },
            )
            pc = geo.find_postcode(address)
            hit = geo.lookup_postcode(pc) if pc else None
            loc = (hit["lat"], hit["lng"], None) if hit and hit.get("lat") else geo.locate_text(address)
            if loc:
                it.lat, it.lng = loc[0], loc[1]
            yield it


register(
    Source(
        "planning-mid-ulster",
        "Mid Ulster District Council",
        MU_LIST,
        "planning",
        _fetch_mid_ulster,
        every_hours=24,
        group="planning",
    )
)
