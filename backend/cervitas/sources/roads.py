"""Roadworks, road closures and traffic incidents from DfI TrafficwatchNI."""

from __future__ import annotations

import re
from collections.abc import Iterable

import httpx

from .. import config, http
from ..items import Item, clean_text, to_iso
from .base import Source, register

BASE = "https://trafficwatchni.com/twni"
LAYERS = {"ROAD_WORKS": "roadworks", "INCIDENTS": "incident", "EVENTS": "event"}


def _map_data(layers: str) -> dict:
    if not (http.allowed(f"{BASE}/roadworks") and http.allowed(f"{BASE}/map/mapData")):
        raise http.Disallowed("robots.txt disallows TrafficwatchNI map data")
    # The map endpoint needs the session cookie + CSRF token the roadworks page hands out.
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
        return r.json().get("mapData", {})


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
    data = _map_data(",".join(LAYERS))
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


def _tidy_road_title(t: str) -> str:
    # "U2215, LEIGHINMOHR AVENUE, BALLYMENA - Road closure" -> "Leighinmohr Avenue, Ballymena – Road closure"
    parts = [p.strip() for p in t.split(",") if p.strip()]
    if parts and re.fullmatch(r"[ABCMU]\d{1,5}", parts[0]):
        road_no, parts = parts[0], parts[1:]
    else:
        road_no = None
    out = ", ".join(p.title() if p.isupper() else p for p in parts)
    out = re.sub(r",?\s*[–-]\s*", " – ", out).strip(" –")
    out = out.replace("'S ", "'s ")
    return f"{out} ({road_no})" if road_no and road_no[0] in "AM" else out or t


register(
    Source(
        "trafficwatchni", "DfI TrafficwatchNI", f"{BASE}/roadworks", "roadworks", _fetch, every_hours=3, group="roads"
    )
)
