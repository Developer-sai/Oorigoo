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
    "team_budgets",
    "agent_skills",
    "consultation_sessions",
    "workflow_dsls",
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
    CREATE INDEX IF NOT EXISTS idx_{name}_created ON {name}(created_at);
    """


# --------------------------------------------------------------------------
# Knowledge-graph persistence (org roles/departments/agents/KPIs/rules/skills)
# -- an adjacency list on disk instead of being rebuilt from scratch in RAM
# on every request. See app.services.knowledge_graph.
# --------------------------------------------------------------------------
_GRAPH_SCHEMA = """
CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    weight INTEGER NOT NULL DEFAULT 1,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS graph_edges (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    relation TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_graph_edges_source ON graph_edges(source);
CREATE INDEX IF NOT EXISTS idx_graph_edges_target ON graph_edges(target);
"""

# --------------------------------------------------------------------------
# Cost ledger -- one append-only row per LLM provider call, the basis for
# real $ accounting (replacing the old flat-hourly-rate ROI heuristic).
# See app.services.cost_ledger.
# --------------------------------------------------------------------------
_COST_LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS cost_ledger (
    id TEXT PRIMARY KEY,
    run_id TEXT,
    agent_id TEXT,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cost_ledger_run ON cost_ledger(run_id);
CREATE INDEX IF NOT EXISTS idx_cost_ledger_created ON cost_ledger(created_at);
"""

# --------------------------------------------------------------------------
# Document version DAG -- immutable, content-addressed snapshots keyed by
# the Merkle root already computed in bi_engine.py, giving version history
# "for free" instead of overwrite-in-place. See app.services.bi_engine.
# --------------------------------------------------------------------------
_DOC_VERSIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS document_versions (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    merkle_root TEXT NOT NULL,
    parent_root TEXT,
    snapshot TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_versions_filename ON document_versions(filename);
"""

# --------------------------------------------------------------------------
# Full-text search over the audit log (governance.py). A plain (non
# external-content) FTS5 table: application code inserts a row alongside
# every audit_log doc-table write, so search doesn't depend on audit_log's
# TEXT primary key lining up with FTS5's integer rowid requirements.
# --------------------------------------------------------------------------
_AUDIT_FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS audit_log_fts USING fts5(
    id UNINDEXED, run_id UNINDEXED, event, detail, actor
);
"""

# --------------------------------------------------------------------------
# Observability: one row per agent-step span, so "it broke at step 14 of
# 30" is answerable by a query instead of grepping logs after the fact.
# See app.services.tracing.
# --------------------------------------------------------------------------
_TRACE_SPANS_SCHEMA = """
CREATE TABLE IF NOT EXISTS trace_spans (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    step_index INTEGER NOT NULL,
    agent_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms REAL,
    input_excerpt TEXT NOT NULL DEFAULT '',
    output_excerpt TEXT NOT NULL DEFAULT '',
    error TEXT,
    metadata TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_trace_spans_run ON trace_spans(run_id);
CREATE INDEX IF NOT EXISTS idx_trace_spans_run_step ON trace_spans(run_id, step_index);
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
        conn.executescript(_GRAPH_SCHEMA)
        conn.executescript(_COST_LEDGER_SCHEMA)
        conn.executescript(_DOC_VERSIONS_SCHEMA)
        try:
            conn.executescript(_AUDIT_FTS_SCHEMA)
        except sqlite3.OperationalError:
            # FTS5 isn't compiled into every sqlite3 build (rare, but possible
            # on some minimal Linux distros). Audit search degrades to the
            # linear scan in governance.py rather than failing startup.
            pass
        conn.executescript(_TRACE_SPANS_SCHEMA)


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


def doc_page(table: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """Bounded page of the most recent rows -- for callers that must not load
    an entire (potentially huge) history table into memory at once."""
    assert table in DOC_TABLES
    with connect() as conn:
        rows = conn.execute(
            f"SELECT data FROM {table} ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
        ).fetchall()
    return [json.loads(r["data"]) for r in rows]


def doc_in_range(table: str, start: str, end: str) -> list[dict]:
    """Rows with created_at in [start, end), using the idx_{table}_created
    index -- an actual SQL range query instead of loading everything into a
    Python list and filtering client-side."""
    assert table in DOC_TABLES
    with connect() as conn:
        rows = conn.execute(
            f"SELECT data FROM {table} WHERE created_at >= ? AND created_at < ? ORDER BY created_at",
            (start, end),
        ).fetchall()
    return [json.loads(r["data"]) for r in rows]


# --------------------------------------------------------------------------
# Graph persistence
# --------------------------------------------------------------------------

def graph_upsert_node(node_id: str, kind: str, label: str, weight: int, metadata: dict, created_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO graph_nodes (id, kind, label, weight, metadata, created_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET weight = excluded.weight, metadata = excluded.metadata",
            (node_id, kind, label, weight, json.dumps(metadata), created_at),
        )


def graph_upsert_edge(edge_id: str, source: str, target: str, relation: str, created_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO graph_edges (id, source, target, relation, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO NOTHING",
            (edge_id, source, target, relation, created_at),
        )


def graph_all_nodes() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM graph_nodes").fetchall()
    return [{**dict(r), "metadata": json.loads(r["metadata"])} for r in rows]


def graph_all_edges() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM graph_edges").fetchall()
    return [dict(r) for r in rows]


def graph_clear() -> None:
    with connect() as conn:
        conn.execute("DELETE FROM graph_nodes")
        conn.execute("DELETE FROM graph_edges")


# --------------------------------------------------------------------------
# Cost ledger
# --------------------------------------------------------------------------

def cost_ledger_insert(
    entry_id: str, run_id: str | None, agent_id: str | None, provider: str, model: str,
    input_tokens: int, output_tokens: int, cost_usd: float, created_at: str,
) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO cost_ledger (id, run_id, agent_id, provider, model, input_tokens, "
            "output_tokens, cost_usd, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (entry_id, run_id, agent_id, provider, model, input_tokens, output_tokens, cost_usd, created_at),
        )


def cost_ledger_all(limit: int = 5000) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM cost_ledger ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def cost_ledger_for_run(run_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM cost_ledger WHERE run_id = ? ORDER BY created_at", (run_id,)
        ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------
# Document version DAG
# --------------------------------------------------------------------------

def doc_version_insert(version_id: str, filename: str, merkle_root: str, parent_root: str | None,
                        snapshot: dict, created_at: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO document_versions (id, filename, merkle_root, parent_root, snapshot, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            (version_id, filename, merkle_root, parent_root, json.dumps(snapshot), created_at),
        )


def doc_versions_for_filename(filename: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM document_versions WHERE filename = ? ORDER BY created_at", (filename,)
        ).fetchall()
    return [{**dict(r), "snapshot": json.loads(r["snapshot"])} for r in rows]


# --------------------------------------------------------------------------
# Audit log full-text search
# --------------------------------------------------------------------------

def audit_fts_insert(entry_id: str, run_id: str, event: str, detail: str, actor: str) -> None:
    try:
        with connect() as conn:
            conn.execute(
                "INSERT INTO audit_log_fts (id, run_id, event, detail, actor) VALUES (?, ?, ?, ?, ?)",
                (entry_id, run_id, event, detail, actor),
            )
    except sqlite3.OperationalError:
        pass  # FTS5 unavailable on this build -- see init_db()


def trace_span_upsert(span: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO trace_spans (id, run_id, step_index, agent_id, agent_name, status, "
            "started_at, finished_at, duration_ms, input_excerpt, output_excerpt, error, metadata) "
            "VALUES (:id, :run_id, :step_index, :agent_id, :agent_name, :status, :started_at, "
            ":finished_at, :duration_ms, :input_excerpt, :output_excerpt, :error, :metadata) "
            "ON CONFLICT(id) DO UPDATE SET status=excluded.status, finished_at=excluded.finished_at, "
            "duration_ms=excluded.duration_ms, output_excerpt=excluded.output_excerpt, "
            "error=excluded.error, metadata=excluded.metadata",
            {**span, "metadata": json.dumps(span.get("metadata", {}))},
        )


def trace_spans_for_run(run_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM trace_spans WHERE run_id = ? ORDER BY step_index", (run_id,)
        ).fetchall()
    return [{**dict(r), "metadata": json.loads(r["metadata"])} for r in rows]


def trace_span_at(run_id: str, step_index: int) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM trace_spans WHERE run_id = ? AND step_index = ?", (run_id, step_index)
        ).fetchone()
    return {**dict(row), "metadata": json.loads(row["metadata"])} if row else None


def audit_fts_search(query: str, limit: int = 50) -> list[str]:
    """Returns matching audit_log entry ids, ranked by FTS5's built-in bm25()."""
    try:
        with connect() as conn:
            rows = conn.execute(
                "SELECT id FROM audit_log_fts WHERE audit_log_fts MATCH ? ORDER BY bm25(audit_log_fts) LIMIT ?",
                (query, limit),
            ).fetchall()
        return [r["id"] for r in rows]
    except sqlite3.OperationalError:
        return []
