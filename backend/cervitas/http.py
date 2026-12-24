"""Shared, polite HTTP client: browser-like UA, retries, per-host pacing."""

from __future__ import annotations

import threading
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from . import config

_client: httpx.Client | None = None
_lock = threading.Lock()
_last_hit: dict[str, float] = {}
MIN_INTERVAL = 0.6  # seconds between requests to the same host
ROBOTS_AGENT = "CervitasNI"


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            headers={
                "User-Agent": config.USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-GB,en;q=0.9",
            },
            timeout=config.HTTP_TIMEOUT,
            follow_redirects=True,
        )
    return _client


def _pace(url: str) -> None:
    host = urlparse(url).netloc
    with _lock:
        wait = _last_hit.get(host, 0) + MIN_INTERVAL - time.monotonic()
        _last_hit[host] = time.monotonic() + max(wait, 0)
    if wait > 0:
        time.sleep(wait)


class Disallowed(Exception):
    """The site's robots.txt does not allow us to fetch this URL."""


_robots: dict[str, RobotFileParser | None] = {}


def allowed(url: str) -> bool:
    """robots.txt check (cached per host). Unreachable/missing robots.txt means allowed."""
    p = urlparse(url)
    root = f"{p.scheme}://{p.netloc}"
    with _lock:
        cached = _robots.get(root, False)
    if cached is False:
        rp: RobotFileParser | None = RobotFileParser()
        try:
            r = client().get(root + "/robots.txt", timeout=15)
            if r.status_code == 200 and "text/html" not in r.headers.get("content-type", ""):
                rp.parse(r.text.splitlines())  # type: ignore[union-attr]
            else:
                rp = None
        except httpx.HTTPError:
            rp = None
        with _lock:
            _robots[root] = rp
        cached = rp
    return cached is None or cached.can_fetch(ROBOTS_AGENT, url)


def request(method: str, url: str, *, retries: int = 2, **kw) -> httpx.Response:
    """Polite request. Never retries around a block: 401/403 and robots.txt disallows are final."""
    if not allowed(url):
        raise Disallowed(f"robots.txt disallows {url}")
    last: Exception | None = None
    for attempt in range(retries + 1):
        _pace(url)
        try:
            r = client().request(method, url, **kw)
            if r.status_code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            last = e
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500 and e.response.status_code != 429:
                raise
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    assert last
    raise last


def get(url: str, **kw) -> httpx.Response:
    return request("GET", url, **kw)


def post(url: str, **kw) -> httpx.Response:
    return request("POST", url, **kw)


def get_json(url: str, **kw):
    return get(url, **kw).json()
