"""Roadworks, road closures and traffic incidents from DfI TrafficwatchNI."""

from __future__ import annotations

import re
import time
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

import httpx

from .. import config, geo, http
from ..items import Item, clean_text, to_iso
from .base import Source, register

BASE = "https://trafficwatchni.com/twni"
LAYERS = {"ROAD_WORKS": "roadworks", "INCIDENTS": "incident", "EVENTS": "event"}


PLANNED_DAYS = 21  # the roadworks search allows up to 21 days ahead


def _twni(layers: str, days: int = PLANNED_DAYS) -> dict:
    """One TrafficwatchNI session: the live map's data (today, with coordinates) and the roadworks search for
    the next `days` days (planned works too, but no coordinates). Both need the page's session cookie and
    CSRF token. Returns {"map": {...}, "table": "<html>"}."""
    if not all(http.allowed(f"{BASE}/{p}") for p in ("roadworks", "map/mapData")):
        raise http.Disallowed("robots.txt disallows TrafficwatchNI")
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, follow_redirects=True, timeout=60) as c:
        page = c.get(f"{BASE}/roadworks").text
        tok = re.search(r'name="_csrf" content="([^"]+)"', page)
        hdr = re.search(r'name="_csrf_header" content="([^"]+)"', page)
        if not (tok and hdr):
            raise RuntimeError("TrafficwatchNI CSRF token not found")
        r = c.post(
            f"{BASE}/map/mapData",
            data={"selectedTypes": layers, "roadworksEndDateFilter": ""},
            headers={hdr.group(1): tok.group(1), "X-Requested-With": "XMLHttpRequest"},
        )
        r.raise_for_status()
        table = ""
        if days:
            time.sleep(2)
            today = date.today()
            t = c.post(
                f"{BASE}/roadworks",
                data={
                    "_csrf": tok.group(1),
                    "period": "RANGE",
                    "roadType": "",
                    "searchText": "",
                    "fromDate": today.strftime("%d/%m/%Y"),
                    "toDate": (today + timedelta(days=days - 1)).strftime("%d/%m/%Y"),
                },
            )
            t.raise_for_status()
            table = t.text
        return {"map": r.json().get("mapData", {}), "table": table}


_DATE_RANGE = re.compile(
    r"from\s+(?:(\d{1,2}:\d{2})\s+on\s+)?(\w{3}\s+\d{1,2}\w*\s+\w+\s+\d{4})"
    r"\s+to\s+(?:(\d{1,2}:\d{2})\s+on\s+)?(\w{3}\s+\d{1,2}\w*\s+\w+\s+\d{4})",
    re.I,
)


def _dates(description: str, start_hint: str | None) -> tuple[str | None, str | None]:
    m = _DATE_RANGE.search(description)
    if m:
        st = to_iso(f"{m.group(2)} {m.group(1) or '00:00'}")
        en = to_iso(f"{m.group(4)} {m.group(3) or '23:59'}")
        return st, en
    return to_iso(start_hint), None


def _fetch() -> Iterable[Item]:
    got = _twni(",".join(LAYERS))
    data = got["map"]
    on_map = {str(m["id"]) for m in data.get("ROAD_WORKS", []) or []}
    yield from (i for i in parse_planned(got["table"]) if i.external_id.split(":")[1] not in on_map)
    for layer, kind in LAYERS.items():
        for m in data.get(layer, []) or []:
            det = m.get("details") or {}
            desc_html = det.get("description") or ""
            desc = clean_text(desc_html)
            title = (m.get("summary") or "").strip(" ,-")
            title = re.sub(r"\s*,\s*,", ",", title)
            title = re.sub(r"\s+-\s+", " – ", title)
            start, end = _dates(desc, det.get("start"))
            reason = re.search(r"Reason:\s*([^\n]+)", desc)
            diversion = re.search(r"Alternative Route Via:\s*(.+?)(?:Diversion 2:|$)", desc, re.S)
            yield Item(
                source_id="trafficwatchni",
                external_id=f"{layer}:{m['id']}",
                type="roadworks",
                title=_tidy_road_title(title),
                url=f"{BASE}/roadworks#roadwork-{m['id']}" if layer == "ROAD_WORKS" else f"{BASE}/",
                summary=desc,
                body=desc_html,
                published_at=to_iso(m.get("lastUpdated")),
                starts_at=start,
                ends_at=end,
                lat=m.get("latitude"),
                lng=m.get("longitude"),
                location_label=det.get("locationSummary") or title,
                extra={
                    "kind": kind,
                    "road": title.split(",")[0].strip() if "," in title else None,
                    "severity": (det.get("severity") or "").lower() or None,
                    "delay": det.get("delays"),
                    "reason": reason.group(1).strip() if reason else None,
                    "diversion": " ".join(diversion.group(1).split())[:400] if diversion else None,
                    "closure": "closure" in title.lower(),
                },
            )


ROW = re.compile(
    r'(?s)<tr id="roadwork-(\d+)" class="roadwork[^"]*?\b(low|medium|high)?"[^>]*>(.*?)(?=<tr id="roadwork-|</tbody>)'
)


def parse_planned(html: str) -> list[Item]:
    """Rows of the roadworks search (today plus planned works). They carry no coordinates, so each is placed
    at the town it names (approx_location), and the live map's exact point is used where it has one."""
    out = []
    for rid, severity, row in ROW.findall(html or ""):
        title_m = re.search(r'roadworkRowTitle[^"]*">\s*(.*?)\s*</div>', row, re.S)
        if not title_m:
            continue
        title = re.sub(r"\s*,\s*,", ",", " ".join(clean_text(title_m.group(1)).split())).strip(" ,-")
        details = row[row.find("roadwork-details") :]
        text = clean_text(re.sub(r"<[^>]+>", "\n", details))
        loc = re.search(r"Location\s+(.+?)\s+Description", text, re.S)
        desc_m = re.search(r"Description\s+(.+?)(?:\s+\d{2}/\d{2}/\d{4}\s|$)", text, re.S)
        desc = " ".join((desc_m.group(1) if desc_m else "").split())
        dates = re.findall(r"\b(\d{2})/(\d{2})/(\d{4})\b", text)
        start = end = None
        if len(dates) >= 2:
            start = to_iso(datetime(int(dates[0][2]), int(dates[0][1]), int(dates[0][0]), tzinfo=UTC))
            end = to_iso(datetime(int(dates[1][2]), int(dates[1][1]), int(dates[1][0]), 23, 59, tzinfo=UTC))
        town = title.split(" - ")[0]
        place = geo.locate_text(town) or geo.locate_text(title)
        reason = re.search(r"Reason:\s*([^\n]+)", desc)
        out.append(
            Item(
                source_id="trafficwatchni",
                external_id=f"ROAD_WORKS:{rid}",
                type="roadworks",
                title=_tidy_road_title(title),
                url=f"{BASE}/roadworks#roadwork-{rid}",
                summary=desc[:600],
                body=desc,
                starts_at=start,
                ends_at=end,
                lat=place[0] if place else None,
                lng=place[1] if place else None,
                location_label=" ".join(loc.group(1).split())[:200] if loc else town,
                extra={
                    "kind": "roadworks",
                    "road": title.split(",")[0].strip() if "," in title else None,
                    "severity": severity or None,
                    "reason": reason.group(1).strip() if reason else None,
                    "closure": "closure" in title.lower(),
                    "approx_location": True,
                    "planned": bool(start and start[:10] > date.today().isoformat()),
                },
            )
        )
    return out


def _tidy_road_title(t: str) -> str:
    # "U2215, LEIGHINMOHR AVENUE, BALLYMENA - Road closure" -> "Leighinmohr Avenue, Ballymena – Road closure"
    parts = [p.strip() for p in t.split(",") if p.strip()]
    if parts and re.fullmatch(r"[ABCMU]\d{1,5}", parts[0]):
        road_no, parts = parts[0], parts[1:]
    else:
        road_no = None
    out = ", ".join(p.title() if p.isupper() else p for p in parts)
    out = re.sub(r",?\s*[–-]\s*", " – ", out).strip(" –")
    out = re.sub(r"\b[A-Z][A-Z'’]+\b", lambda m: m.group(0).title(), out)  # "BALLYMENA" -> "Ballymena"
    out = out.replace("'S ", "'s ").replace("’S ", "’s ")
    return f"{out} ({road_no})" if road_no and road_no[0] in "AM" else out or t


register(
    Source(
        "trafficwatchni", "DfI TrafficwatchNI", f"{BASE}/roadworks", "roadworks", _fetch, every_hours=3, group="roads"
    )
)
