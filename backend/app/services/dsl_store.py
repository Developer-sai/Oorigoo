"""Persistence for WorkflowGraphDSL, mirroring app.services.workforce_
generator's in-memory-dict-plus-SQLite-doc-store pattern for WorkforceTeam
-- a DSL is planned once (app.services.workflow_planner) and then revised
conversationally over multiple requests (add a node, make two nodes
parallel, ...), so it needs the same durable, get-by-id/list/persist
lifecycle a WorkforceTeam already has, not a one-shot stateless call.
"""
from __future__ import annotations

from app.core import db as _db
from app.core.schemas import WorkflowGraphDSL

_DOC_TABLE = "workflow_dsls"
_dsls: dict[str, WorkflowGraphDSL] = {}


def _load() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            dsl = WorkflowGraphDSL.model_validate(raw)
            _dsls[dsl.id] = dsl
        except Exception:
            continue


def save(dsl: WorkflowGraphDSL) -> WorkflowGraphDSL:
    _dsls[dsl.id] = dsl
    _db.doc_upsert(_DOC_TABLE, dsl.id, dsl.model_dump(), created_at=dsl.created_at)
    return dsl


_load()


def get(dsl_id: str) -> WorkflowGraphDSL | None:
    return _dsls.get(dsl_id)


def list_all() -> list[WorkflowGraphDSL]:
    return sorted(_dsls.values(), key=lambda d: d.created_at, reverse=True)
