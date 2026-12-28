"""SQLite persistence layer (storage only — NO WHERE/ORDER BY/LIKE/GROUP BY/JOIN)."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    domain TEXT DEFAULT '',
    website TEXT DEFAULT '',
    category TEXT DEFAULT '',
    city TEXT DEFAULT '',
    country TEXT DEFAULT '',
    address TEXT DEFAULT '',
    postcode TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    email TEXT DEFAULT '',
    opening_hours TEXT DEFAULT '',
    reg_no TEXT DEFAULT '',
    brand TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    source_name TEXT DEFAULT '',
    fetched_at TEXT DEFAULT '',
    quality_score INTEGER DEFAULT 0,
    lead_score INTEGER DEFAULT 0,
    lead_stage TEXT DEFAULT 'New',
    merged_into TEXT DEFAULT '',
    deleted INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS campaigns (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    target_category TEXT DEFAULT '',
    target_country TEXT DEFAULT '',
    seed_url TEXT DEFAULT '',
    job_ids_json TEXT DEFAULT '[]',
    status TEXT DEFAULT 'active',
    created_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS crawl_jobs (
    id TEXT PRIMARY KEY,
    seed_url TEXT NOT NULL,
    mode TEXT DEFAULT 'bfs',
    max_depth INTEGER DEFAULT 2,
    max_pages INTEGER DEFAULT 25,
    max_domains INTEGER DEFAULT 1,
    rate_limit_ms INTEGER DEFAULT 200,
    status TEXT DEFAULT 'queued',
    pages_fetched INTEGER DEFAULT 0,
    pages_failed INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    frontier_json TEXT DEFAULT '[]',
    visited_json TEXT DEFAULT '[]',
    pages_json TEXT DEFAULT '[]',
    log_json TEXT DEFAULT '[]',
    created_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS relationships (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_type TEXT NOT NULL,
    evidence TEXT DEFAULT '',
    created_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS collections (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    company_ids_json TEXT DEFAULT '[]',
    query_json TEXT DEFAULT '{}',
    created_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    entity_type TEXT DEFAULT '',
    entity_id TEXT DEFAULT '',
    message TEXT DEFAULT '',
    created_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    seed_url TEXT NOT NULL,
    mode TEXT DEFAULT 'bfs',
    max_depth INTEGER DEFAULT 1,
    max_pages INTEGER DEFAULT 10,
    interval_seconds INTEGER DEFAULT 3600,
    priority INTEGER DEFAULT 5,
    next_run_ts REAL DEFAULT 0,
    last_run_ts REAL DEFAULT 0,
    missed_policy TEXT DEFAULT 'run_once',
    enabled INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS merge_undos (
    id TEXT PRIMARY KEY,
    keeper_id TEXT NOT NULL,
    merged_id TEXT NOT NULL,
    previous_json TEXT NOT NULL,
    created_at TEXT DEFAULT ''
);
"""

_TABLE_COLUMNS: dict[str, list[str]] = {
    "companies": [
        "id", "name", "normalized_name", "domain", "website", "category",
        "city", "country", "address", "postcode", "phone", "email",
        "opening_hours", "reg_no", "brand", "source_url", "source_name",
        "fetched_at", "quality_score", "lead_score", "lead_stage",
        "merged_into", "deleted",
    ],
    "campaigns": ["id", "name", "description", "target_category", "target_country", "seed_url", "job_ids_json", "status", "created_at"],
    "crawl_jobs": [
        "id", "seed_url", "mode", "max_depth", "max_pages", "max_domains",
        "rate_limit_ms", "status", "pages_fetched", "pages_failed", "error_count",
        "frontier_json", "visited_json", "pages_json", "log_json", "created_at", "updated_at",
    ],
    "relationships": ["id", "source_id", "target_id", "edge_type", "evidence", "created_at"],
    "collections": ["id", "name", "description", "company_ids_json", "query_json", "created_at"],
    "events": ["id", "event_type", "entity_type", "entity_id", "message", "created_at"],
    "schedules": [
        "id", "name", "seed_url", "mode", "max_depth", "max_pages",
        "interval_seconds", "priority", "next_run_ts", "last_run_ts",
        "missed_policy", "enabled",
    ],
    "merge_undos": ["id", "keeper_id", "merged_id", "previous_json", "created_at"],
}


class SQLiteRepository:
    """Thread-safe SQLite persistence wrapper.

    Strict DSA rule: only CREATE TABLE, full-table SELECT *, primary-key DELETE,
    and transactional INSERT OR REPLACE are allowed.
    """

    def __init__(self, db_path: str | Path = "data/orvik.db") -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.executescript(SCHEMA_SQL)
            # Safe migration for existing databases created before campaign crawl fields
            cols = {row[1] for row in self._conn.execute("PRAGMA table_info(campaigns)").fetchall()}
            if "seed_url" not in cols:
                self._conn.execute("ALTER TABLE campaigns ADD COLUMN seed_url TEXT DEFAULT ''")
            if "job_ids_json" not in cols:
                self._conn.execute("ALTER TABLE campaigns ADD COLUMN job_ids_json TEXT DEFAULT '[]'")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def load_all(self, table: str) -> list[dict[str, Any]]:
        if table not in _TABLE_COLUMNS:
            raise ValueError(f"Unknown table: {table}")
        with self._lock:
            cur = self._conn.execute(f"SELECT * FROM {table}")
            return [dict(row) for row in cur.fetchall()]

    def upsert(self, table: str, record: dict[str, Any]) -> None:
        self.upsert_many(table, [record])

    def upsert_many(self, table: str, records: list[dict[str, Any]]) -> None:
        if table not in _TABLE_COLUMNS:
            raise ValueError(f"Unknown table: {table}")
        if not records:
            return
        cols = _TABLE_COLUMNS[table]
        placeholders = ", ".join(["?"] * len(cols))
        col_list = ", ".join(cols)
        sql = f"INSERT OR REPLACE INTO {table} ({col_list}) VALUES ({placeholders})"
        rows = [tuple(rec.get(c, "" if c != "deleted" else 0) for c in cols) for rec in records]
        with self._lock:
            try:
                self._conn.execute("BEGIN")
                self._conn.executemany(sql, rows)
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def delete_by_id(self, table: str, record_id: str) -> None:
        if table not in _TABLE_COLUMNS:
            raise ValueError(f"Unknown table: {table}")
        with self._lock:
            self._conn.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
            self._conn.commit()


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def json_loads(text: str | None, default: Any) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return default
