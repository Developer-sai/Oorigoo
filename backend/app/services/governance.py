"""Human Governance Layer: approval queue + immutable, tamper-evident audit log.

AI agents recommend; humans approve, modify, or reject before anything is
published. This module is the system of record for that checkpoint.
Persisted to SQLite so the queue and audit trail survive a restart.

── CS techniques applied ───────────────────────────────────────────────────
1. Hash-chained audit log: each entry stores SHA256(prev_entry_hash +
   payload) (see AuditLogEntry.entry_hash in app.core.schemas). The log was
   already append-only *in intent* -- nothing ever mutated an old entry --
   but had no way to prove that after the fact. verify_audit_chain() walks
   the chain and reports the first broken link, the same tamper-evidence
   idea blockchains use, without needing a blockchain.
2. Bloom filter: an O(1) "definitely no entries for this run_id" pre-check
   before audit_log_for() does its linear scan.
3. Interval tree: open_requests_at(timestamp) answers "which governance
   requests were still pending at time T" via interval-overlap query over
   each request's [created_at, decided_at-or-now) window, instead of a
   linear scan re-parsing every request's timestamps on every call.
4. LSM-style tiered archival: archive_old_entries() compacts entries older
   than a cutoff out of the hot in-memory list into an append-only cold
   file, so _audit_log stays bounded by recency instead of every module
   loading an ever-growing full history into RAM at process start forever.
5. Reservoir sampling: sample_audit_log() draws a uniform random sample of
   a chosen size in one pass, for dashboard aggregates over a history too
   large to summarize exactly.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone

from app.core import config
from app.core import db as _db
from app.core.schemas import AuditLogEntry, GovernanceDecision, GovernanceRequest, GovernanceStatus
from app.core.utils import now_iso as _now
from app.services.interval_tree import IntervalTree
from app.services.prob_structures import BloomFilter
from app.services.text_diff import myers_diff

_REQUESTS_TABLE = "governance_requests"
_AUDIT_TABLE = "audit_log"

_queue: dict[str, GovernanceRequest] = {}
_audit_log: list[AuditLogEntry] = []
_run_id_bloom = BloomFilter(size=8192, num_hashes=3)
_last_entry_hash = ""

_DECISION_TO_STATUS = {
    GovernanceDecision.APPROVE: GovernanceStatus.APPROVED,
    GovernanceDecision.MODIFY: GovernanceStatus.MODIFIED,
    GovernanceDecision.REJECT: GovernanceStatus.REJECTED,
}


def _load() -> None:
    global _last_entry_hash
    for raw in _db.doc_all(_REQUESTS_TABLE):
        try:
            req = GovernanceRequest.model_validate(raw)
            _queue[req.id] = req
        except Exception:
            continue
    for raw in _db.doc_all(_AUDIT_TABLE):
        try:
            entry = AuditLogEntry.model_validate(raw)
        except Exception:
            continue
        _audit_log.append(entry)
        _run_id_bloom.add(entry.run_id)
    _audit_log.sort(key=lambda e: e.timestamp)
    if _audit_log:
        _last_entry_hash = _audit_log[-1].entry_hash


def _persist_request(req: GovernanceRequest) -> None:
    _db.doc_upsert(_REQUESTS_TABLE, req.id, req.model_dump(), parent_id=req.run_id, created_at=req.created_at)


def _entry_hash(prev_hash: str, entry: AuditLogEntry) -> str:
    payload = f"{prev_hash}|{entry.id}|{entry.run_id}|{entry.event}|{entry.detail}|{entry.actor}|{entry.timestamp}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _append_audit_entry(entry: AuditLogEntry) -> AuditLogEntry:
    global _last_entry_hash
    entry.prev_hash = _last_entry_hash
    entry.entry_hash = _entry_hash(_last_entry_hash, entry)
    _last_entry_hash = entry.entry_hash

    _audit_log.append(entry)
    _run_id_bloom.add(entry.run_id)
    _db.doc_upsert(_AUDIT_TABLE, entry.id, entry.model_dump(), parent_id=entry.run_id, created_at=entry.timestamp)
    _db.audit_fts_insert(entry.id, entry.run_id, entry.event, entry.detail, entry.actor)
    return entry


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

    _append_audit_entry(AuditLogEntry(
        run_id=run_id,
        event="governance_request_created",
        detail=f"{agent_name} output is awaiting human approval",
    ))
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
    if decision == GovernanceDecision.MODIFY and modified_output is not None:
        # Myers diff: a surgical record of exactly what changed between the
        # AI's recommendation and the reviewer's edit, so the audit trail
        # doesn't reduce to "here are two blobs, good luck comparing them."
        ops = myers_diff(req.recommendation.splitlines(), modified_output.splitlines())
        added = sum(1 for op, _ in ops if op == "insert")
        removed = sum(1 for op, _ in ops if op == "delete")
        req.diff_summary = f"+{added}/-{removed} lines vs. the AI recommendation"
    req.decided_at = _now()
    _persist_request(req)

    _append_audit_entry(AuditLogEntry(
        run_id=req.run_id,
        event=f"governance_{decision.value}",
        detail=notes or f"{reviewer} chose {decision.value}",
        actor=reviewer,
    ))
    return req


def audit_log_for(run_id: str) -> list[AuditLogEntry]:
    if run_id not in _run_id_bloom:
        return []  # Bloom filter: definitely no entries -- skip the scan entirely
    return [e for e in _audit_log if e.run_id == run_id]


def all_audit_log() -> list[AuditLogEntry]:
    return sorted(_audit_log, key=lambda e: e.timestamp, reverse=True)


# --------------------------------------------------------------------------
# Hash-chain integrity verification
# --------------------------------------------------------------------------

def verify_audit_chain() -> dict:
    """Walks the (currently hot, i.e. not yet archived -- see
    archive_old_entries()) audit log in chronological order, recomputing
    each entry's hash from its stored prev_hash + payload. Returns
    {valid, checked, broken_at} -- broken_at is the id of the first entry
    whose stored hash doesn't match what its content + prev_hash actually
    produce (a sign the entry was altered after the fact), or None if the
    chain verifies clean.

    Trusts the first hot entry's own prev_hash as the starting anchor
    rather than requiring it to be "" (genesis): once older entries have
    been archived, this function only has access to what's still in
    memory. This still catches tampering of every entry's own content and
    of any hot entry's prev_hash pointing to the wrong predecessor -- the
    one thing it cannot detect is tampering of the very first hot entry's
    anchor against a now-archived predecessor, an inherent limit of any
    hot/cold split without also re-verifying the cold archive.
    """
    entries = sorted(_audit_log, key=lambda e: e.timestamp)
    if not entries:
        return {"valid": True, "checked": 0, "broken_at": None}

    prev_hash = entries[0].prev_hash
    for entry in entries:
        if entry.prev_hash != prev_hash or entry.entry_hash != _entry_hash(prev_hash, entry):
            return {"valid": False, "checked": len(_audit_log), "broken_at": entry.id}
        prev_hash = entry.entry_hash
    return {"valid": True, "checked": len(_audit_log), "broken_at": None}


# --------------------------------------------------------------------------
# Full-text audit search (SQLite FTS5, see app.core.db)
# --------------------------------------------------------------------------

def search_audit_log(query: str, limit: int = 50) -> list[AuditLogEntry]:
    ids = _db.audit_fts_search(query, limit=limit)
    by_id = {e.id: e for e in _audit_log}
    return [by_id[i] for i in ids if i in by_id]


# --------------------------------------------------------------------------
# Interval tree -- "which governance requests were open at time T"
# --------------------------------------------------------------------------

def open_requests_at(timestamp: str) -> list[GovernanceRequest]:
    """Governance requests whose [created_at, decided_at-or-now) window
    contains `timestamp` -- an interval-overlap query instead of a linear
    scan re-parsing every request's timestamps on every call."""
    tree = IntervalTree()
    now = _now()
    for req in _queue.values():
        tree.insert(req.created_at, req.decided_at or now, req.id)
    by_id = {r.id: r for r in _queue.values()}
    return [by_id[rid] for rid in tree.query_point(timestamp) if rid in by_id]


# --------------------------------------------------------------------------
# LSM-style tiered archival
# --------------------------------------------------------------------------

_ARCHIVE_DIR = config.DATA_DIR / "audit_archive"


def archive_old_entries(older_than_days: int = 90) -> int:
    """Compacts audit entries older than `older_than_days` out of the hot
    in-memory list into an append-only cold-storage file, so _audit_log
    (and every module that _load()s it fully into RAM at startup) stays
    bounded by recency instead of growing forever with the org's full
    history. The SQLite audit_log table is untouched -- this only affects
    what's resident in memory; verify_audit_chain() still needs the full
    table (via a fresh _load()) to check archived entries.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=older_than_days)).isoformat()
    to_archive = [e for e in _audit_log if e.timestamp < cutoff]
    if not to_archive:
        return 0

    _ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    archive_file = _ARCHIVE_DIR / f"audit_before_{cutoff[:10]}.jsonl"
    with archive_file.open("a", encoding="utf-8") as f:
        for entry in to_archive:
            f.write(entry.model_dump_json() + "\n")

    archived_ids = {e.id for e in to_archive}
    _audit_log[:] = [e for e in _audit_log if e.id not in archived_ids]
    return len(to_archive)


# --------------------------------------------------------------------------
# Reservoir sampling
# --------------------------------------------------------------------------

def sample_audit_log(k: int = 100) -> list[AuditLogEntry]:
    """Algorithm R: a uniform-random sample of size k drawn in a single
    pass over the log, for dashboard aggregates over a history too large
    to summarize exactly."""
    reservoir: list[AuditLogEntry] = []
    for i, entry in enumerate(_audit_log):
        if i < k:
            reservoir.append(entry)
        else:
            j = random.randint(0, i)
            if j < k:
                reservoir[j] = entry
    return reservoir
