"""Human Governance Layer: approval queue + immutable audit log.

AI agents recommend; humans approve, modify, or reject before anything is
published. This module is the system of record for that checkpoint.
Persisted to SQLite so the queue and audit trail survive a restart.
"""
from __future__ import annotations

from datetime import datetime, timezone

from app.core import db as _db
from app.core.schemas import AuditLogEntry, GovernanceDecision, GovernanceRequest, GovernanceStatus

_REQUESTS_TABLE = "governance_requests"
_AUDIT_TABLE = "audit_log"

_queue: dict[str, GovernanceRequest] = {}
_audit_log: list[AuditLogEntry] = []

_DECISION_TO_STATUS = {
    GovernanceDecision.APPROVE: GovernanceStatus.APPROVED,
    GovernanceDecision.MODIFY: GovernanceStatus.MODIFIED,
    GovernanceDecision.REJECT: GovernanceStatus.REJECTED,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load() -> None:
    for raw in _db.doc_all(_REQUESTS_TABLE):
        try:
            req = GovernanceRequest.model_validate(raw)
            _queue[req.id] = req
        except Exception:
            continue
    for raw in _db.doc_all(_AUDIT_TABLE):
        try:
            _audit_log.append(AuditLogEntry.model_validate(raw))
        except Exception:
            continue


def _persist_request(req: GovernanceRequest) -> None:
    _db.doc_upsert(_REQUESTS_TABLE, req.id, req.model_dump(), parent_id=req.run_id, created_at=req.created_at)


def _persist_audit_entry(entry: AuditLogEntry) -> None:
    _db.doc_upsert(_AUDIT_TABLE, entry.id, entry.model_dump(), parent_id=entry.run_id, created_at=entry.timestamp)


_load()


def create_request(
    run_id: str, agent_id: str, agent_name: str, recommendation: str, producer_archetype: str = ""
) -> GovernanceRequest:
    req = GovernanceRequest(
        run_id=run_id,
        step_agent_id=agent_id,
        step_agent_name=agent_name,
        recommendation=recommendation,
        producer_archetype=producer_archetype,
    )
    _queue[req.id] = req
    _persist_request(req)

    entry = AuditLogEntry(
        run_id=run_id,
        event="governance_request_created",
        detail=f"{agent_name} output is awaiting human approval",
    )
    _audit_log.append(entry)
    _persist_audit_entry(entry)
    return req


def get_request(request_id: str) -> GovernanceRequest | None:
    return _queue.get(request_id)


def list_pending() -> list[GovernanceRequest]:
    return [r for r in _queue.values() if r.status == GovernanceStatus.PENDING]


def list_all() -> list[GovernanceRequest]:
    return sorted(_queue.values(), key=lambda r: r.created_at, reverse=True)


def decide(
    request_id: str,
    decision: GovernanceDecision,
    reviewer: str,
    notes: str = "",
    modified_output: str | None = None,
) -> GovernanceRequest:
    req = _queue[request_id]
    req.status = _DECISION_TO_STATUS[decision]
    req.reviewer = reviewer
    req.decision_notes = notes
    req.modified_output = modified_output
    req.decided_at = _now()
    _persist_request(req)

    entry = AuditLogEntry(
        run_id=req.run_id,
        event=f"governance_{decision.value}",
        detail=notes or f"{reviewer} chose {decision.value}",
        actor=reviewer,
    )
    _audit_log.append(entry)
    _persist_audit_entry(entry)
    return req


def audit_log_for(run_id: str) -> list[AuditLogEntry]:
    return [e for e in _audit_log if e.run_id == run_id]


def all_audit_log() -> list[AuditLogEntry]:
    return sorted(_audit_log, key=lambda e: e.timestamp, reverse=True)
