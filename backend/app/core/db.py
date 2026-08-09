"""SQLite persistence -- a real database, replacing the old JSON-file store.

Two kinds of tables:
- Relational entities (organizations, teams, users, employees) with real
  typed columns, because these genuinely need relational queries (roster
  by team, search by email, etc.).
- "Document" tables (one row per item: id, parent_id, JSON blob,
  created_at) for the existing Pydantic-model collections (workforce
  teams, workflow runs, governance requests, audit log, learning records,
  integration results). This avoids a full column-by-column rewrite of
  deeply nested models while still giving each item a real row, an index
  on its parent for fast lookups, and a queryable SQLite file on disk.

Single SQLite file (data/oorigoo.db), WAL mode, a short-lived connection
per call -- appropriate for the single-worker deployment documented in
the README. DB_PATH derives from config.DATA_DIR, so the test suite's
isolated temp data dir (see app/tests/conftest.py) automatically gets an
isolated database too.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager

from app.core import config

DB_PATH = config.DATA_DIR / "oorigoo.db"

DOC_TABLES = (
    "workforce_teams",
    "workflow_runs",
    "governance_requests",
    "audit_log",
    "learning_records",
    "integration_results",
)

_RELATIONAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS organizations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS teams (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    department_code TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'employee',
    team_id TEXT REFERENCES teams(id) ON DELETE SET NULL,
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS employees (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    team_id TEXT REFERENCES teams(id) ON DELETE SET NULL,
    full_name TEXT NOT NULL,
    email TEXT,
    role_title TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    workforce_team_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_teams_org ON teams(org_id);
CREATE INDEX IF NOT EXISTS idx_users_org ON users(org_id);
CREATE INDEX IF NOT EXISTS idx_users_team ON users(team_id);
CREATE INDEX IF NOT EXISTS idx_employees_org ON employees(org_id);
CREATE INDEX IF NOT EXISTS idx_employees_team ON employees(team_id);
"""


def _doc_table_schema(name: str) -> str:
    return f"""
    CREATE TABLE IF NOT EXISTS {name} (
        id TEXT PRIMARY KEY,
        parent_id TEXT,
        data TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_{name}_parent ON {name}(parent_id);
    """


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    """Lightweight migration: add a column to an existing table if it isn't
    there yet. CREATE TABLE IF NOT EXISTS alone won't add new columns to a
    database that already exists from before this column was introduced."""
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def init_db() -> None:
    with connect() as conn:
        conn.executescript(_RELATIONAL_SCHEMA)
        for table in DOC_TABLES:
            conn.executescript(_doc_table_schema(table))
        _ensure_column(conn, "users", "token_version", "token_version INTEGER NOT NULL DEFAULT 0")


init_db()


# --------------------------------------------------------------------------
# Generic document-table helpers -- id + optional parent_id + JSON blob.
# `table` is always a hardcoded constant from DOC_TABLES, never user input.
# --------------------------------------------------------------------------

def doc_upsert(table: str, item_id: str, data: dict, parent_id: str | None = None, created_at: str = "") -> None:
    assert table in DOC_TABLES
    with connect() as conn:
        conn.execute(
            f"INSERT INTO {table} (id, parent_id, data, created_at) VALUES (?, ?, ?, ?) "
            f"ON CONFLICT(id) DO UPDATE SET data = excluded.data, parent_id = excluded.parent_id",
            (item_id, parent_id, json.dumps(data), created_at),
        )


def doc_all(table: str) -> list[dict]:
    assert table in DOC_TABLES
    with connect() as conn:
        rows = conn.execute(f"SELECT data FROM {table} ORDER BY created_at").fetchall()
    return [json.loads(r["data"]) for r in rows]


def doc_by_parent(table: str, parent_id: str) -> list[dict]:
    assert table in DOC_TABLES
    with connect() as conn:
        rows = conn.execute(
            f"SELECT data FROM {table} WHERE parent_id = ? ORDER BY created_at", (parent_id,)
        ).fetchall()
    return [json.loads(r["data"]) for r in rows]


def doc_get(table: str, item_id: str) -> dict | None:
    assert table in DOC_TABLES
    with connect() as conn:
        row = conn.execute(f"SELECT data FROM {table} WHERE id = ?", (item_id,)).fetchone()
    return json.loads(row["data"]) if row else None
