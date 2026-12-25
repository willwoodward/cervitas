"""SQLite storage. One file, no server: easy to back up and plenty for NI-scale data."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from . import config

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    body TEXT,
    url TEXT,
    published_at TEXT,
    starts_at TEXT,
    ends_at TEXT,
    closes_at TEXT,
    status_raw TEXT,
    lat REAL,
    lng REAL,
    location_label TEXT,
    council_slug TEXT,
    dea TEXT,
    topics TEXT DEFAULT '[]',
    extra TEXT DEFAULT '{}',
    content_hash TEXT,
    enriched INTEGER DEFAULT 0,
    hidden INTEGER DEFAULT 0,
    reviewed INTEGER DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_id, external_id)
);
CREATE INDEX IF NOT EXISTS idx_items_type ON items(type);
CREATE INDEX IF NOT EXISTS idx_items_council ON items(council_slug);
CREATE INDEX IF NOT EXISTS idx_items_latlng ON items(lat, lng);
CREATE INDEX IF NOT EXISTS idx_items_closes ON items(closes_at);
CREATE INDEX IF NOT EXISTS idx_items_starts ON items(starts_at);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(id UNINDEXED, title, summary, body, tokenize='porter unicode61');

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT,
    type TEXT,
    last_run_at TEXT,
    last_ok INTEGER,
    last_error TEXT,
    last_count INTEGER,
    duration_s REAL
);

-- One row per source run (the last 40 per source), for source-health alerts.
CREATE TABLE IF NOT EXISTS source_runs (
    source_id TEXT NOT NULL,
    run_at TEXT NOT NULL,
    ok INTEGER NOT NULL,
    count INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS source_runs_by_source ON source_runs(source_id, run_at);

-- Bin collection sampling (cervitas/bins.py): one row per grid point.
CREATE TABLE IF NOT EXISTS bin_points (
    id TEXT PRIMARY KEY,          -- council:level:i:j
    council TEXT NOT NULL,
    level INTEGER NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    priority REAL DEFAULT 0,      -- lower first: -1 for boundary points, else km to the nearest town
    postcode TEXT,
    status TEXT DEFAULT 'pending', -- pending | done | empty | none | failed | blocked
    bins TEXT,                    -- JSON list of bins.Bin
    sig TEXT,
    error TEXT,
    checked_at TEXT
);
CREATE INDEX IF NOT EXISTS bin_points_by_council ON bin_points(council, status);
CREATE INDEX IF NOT EXISTS bin_points_by_postcode ON bin_points(postcode);

CREATE TABLE IF NOT EXISTS subscribers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    postcode TEXT NOT NULL,
    lat REAL, lng REAL,
    council_slug TEXT,
    dea TEXT,
    types TEXT DEFAULT '[]',
    topics TEXT DEFAULT '[]',
    frequency TEXT DEFAULT 'weekly',
    radius_km REAL DEFAULT 10,
    plan TEXT DEFAULT 'free',
    plan_status TEXT DEFAULT 'active',
    stripe_customer TEXT,
    token TEXT NOT NULL UNIQUE,
    confirmed INTEGER DEFAULT 0,
    active INTEGER DEFAULT 1,
    created_at TEXT NOT NULL,
    last_sent_at TEXT
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT,
    message TEXT NOT NULL,
    email TEXT,
    created_at TEXT NOT NULL,
    status TEXT DEFAULT 'open',
    public_note TEXT,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subscriber_id INTEGER,
    sent_at TEXT NOT NULL,
    subject TEXT,
    item_count INTEGER,
    backend TEXT
);
"""

_local = threading.local()
_init_lock = threading.Lock()
_initialised = False


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def connect() -> sqlite3.Connection:
    global _initialised
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        _local.conn = conn
    if not _initialised:
        with _init_lock:
            if not _initialised:
                conn.executescript(SCHEMA)
                conn.commit()
                _initialised = True
    return conn


@contextmanager
def tx():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _p(params: Iterable[Any] | Mapping[str, Any]) -> tuple | Mapping[str, Any]:
    return params if isinstance(params, Mapping) else tuple(params)


def query(sql: str, params: Iterable[Any] | Mapping[str, Any] = ()) -> list[sqlite3.Row]:
    return connect().execute(sql, _p(params)).fetchall()


def one(sql: str, params: Iterable[Any] | Mapping[str, Any] = ()) -> sqlite3.Row | None:
    return connect().execute(sql, _p(params)).fetchone()


# ---- small JSON cache (postcodes, representatives, etc.) ----


def cache_get(key: str, max_age_s: float | None = None) -> Any | None:
    row = one("SELECT value, fetched_at FROM cache WHERE key=?", (key,))
    if not row:
        return None
    if max_age_s is not None:
        age = (datetime.now(UTC) - datetime.fromisoformat(row["fetched_at"])).total_seconds()
        if age > max_age_s:
            return None
    return json.loads(row["value"])


def cache_set(key: str, value: Any) -> None:
    with tx() as c:
        c.execute(
            "INSERT INTO cache(key,value,fetched_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, fetched_at=excluded.fetched_at",
            (key, json.dumps(value), now_iso()),
        )
