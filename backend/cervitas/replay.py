"""Record a source's real responses once, then replay them offline in tests.

`cervitas record-fixtures [ids]` runs each source live (politely, like a normal ingest) and saves every
response it got to tests/fixtures/sources/<id>.json.gz, with how many items it found. The parser tests
replay those files: no network, so a change that breaks a parser fails CI before it reaches the daily run.

Responses are matched by method + URL + query/body; if a URL has changed (many sources put today's date
in it), the next unused response for the same path is served instead, then the next unused one from the same
host; anything else gets a 404.
"""

from __future__ import annotations

import base64
import contextlib
import gzip
import json
import re
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import http

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sources"
MAX_BYTES = 4_000_000  # per source, uncompressed; bigger sources are recorded up to this and marked partial


def _patch(*, request, map_data, allowed=None) -> None:
    from .sources import roads

    swaps = [(http, "request", request), (roads, "_twni", map_data)]
    if allowed is not None:
        swaps.append((http, "allowed", allowed))
    for mod, name, fn in swaps:  # (assigning module attributes directly upsets the type checker)
        setattr(mod, name, fn)


def _key(method: str, url: str, kw: dict) -> str:
    params = kw.get("params") or {}
    data = kw.get("data") or kw.get("json") or {}
    return json.dumps([method.upper(), url, sorted(dict(params).items()), sorted(dict(data).items())], default=str)


def _path(url: str) -> str:
    p = urlsplit(url)
    return f"{p.netloc}{p.path}"


@contextlib.contextmanager
def recording(src_id: str) -> Generator[list[dict], None, None]:
    """Patch the HTTP layer so every response is kept (and still returned to the source)."""
    from .sources import roads

    log: list[dict] = []
    real_request, real_map = http.request, roads._twni

    def request(method: str, url: str, **kw) -> httpx.Response:
        r = real_request(method, url, **kw)
        log.append(
            {
                "key": _key(method, url, kw),
                "path": _path(url),
                "url": str(r.url),
                "status": r.status_code,
                "ctype": r.headers.get("content-type", ""),
                "body": base64.b64encode(r.content).decode(),
            }
        )
        return r

    def map_data(layers: str, days: int = roads.PLANNED_DAYS) -> dict:
        d = real_map(layers, days)
        table = d.get("table") or ""
        starts = [m.start() for m in re.finditer(r'<tr id="roadwork-', table)]
        if len(starts) > 150:  # keep the fixture small: the first 150 rows are plenty to test the parser
            table = table[: starts[150]] + "</tbody></table>"
        trimmed = table != (d.get("table") or "")
        log.append({"key": f"twni:{layers}:{days}", "path": "twni", "json": {**d, "table": table}, "trimmed": trimmed})
        return d

    _patch(request=request, map_data=map_data)
    try:
        yield log
    finally:
        _patch(request=real_request, map_data=real_map)


@contextlib.contextmanager
def replaying(src_id: str) -> Generator[dict, None, None]:
    """Serve a source's recorded responses instead of the network."""
    from .sources import roads

    fx = load(src_id)
    entries = fx["responses"]
    used: set[int] = set()

    def take(pred) -> dict:
        for i, e in enumerate(entries):
            if i not in used and pred(e):
                used.add(i)
                return e
        raise KeyError("no recorded response left")

    def request(method: str, url: str, **kw) -> httpx.Response:
        k, p = _key(method, url, kw), _path(url)
        e: dict
        try:
            e = take(lambda e: e["key"] == k)
        except KeyError:
            try:
                e = take(lambda e: e.get("path") == p)
            except KeyError:
                try:
                    host = p.split("/")[0]
                    e = take(lambda e: "body" in e and (e.get("path") or "").split("/")[0] == host)
                except KeyError:
                    # Not recorded (e.g. a postcode lookup that was cached when recording): answer "not found".
                    # A source that really needs the page will then find too little and fail its count check.
                    e = {"status": 404, "body": "", "ctype": "text/plain", "url": url}
        resp = httpx.Response(
            e["status"],
            content=base64.b64decode(e["body"]),
            headers={"content-type": e["ctype"]},
            request=httpx.Request(method, e.get("url") or url),
        )
        return resp

    def map_data(layers: str, days: int = roads.PLANNED_DAYS) -> dict:
        return take(lambda e: e["key"] == f"twni:{layers}:{days}")["json"]

    real_request, real_map, real_allowed = http.request, roads._twni, http.allowed
    _patch(request=request, map_data=map_data, allowed=lambda url: True)
    try:
        yield fx
    finally:
        _patch(request=real_request, map_data=real_map, allowed=real_allowed)


def record(src_id: str) -> dict:
    """Run one source live and save what it fetched. Returns a short summary."""
    from .sources import REGISTRY

    src = REGISTRY[src_id]
    with recording(src_id) as log:
        items = list(src.fetch())
    size, kept = 0, []
    for e in log:
        size += len(e.get("body", "")) + len(json.dumps(e.get("json", "")))
        if size > MAX_BYTES:
            break
        kept.append(e)
    out = {
        "source": src_id,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "count": len(items),
        "partial": len(kept) < len(log) or any(e.get("trimmed") for e in kept),
        "responses": kept,
    }
    FIXTURES.mkdir(parents=True, exist_ok=True)
    with gzip.open(FIXTURES / f"{src_id}.json.gz", "wt", encoding="utf-8") as f:
        json.dump(out, f)
    return {"source": src_id, "items": len(items), "responses": len(kept), "partial": out["partial"]}


def load(src_id: str) -> dict:
    with gzip.open(FIXTURES / f"{src_id}.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


def recorded() -> list[str]:
    return sorted(p.name.removesuffix(".json.gz") for p in FIXTURES.glob("*.json.gz"))
