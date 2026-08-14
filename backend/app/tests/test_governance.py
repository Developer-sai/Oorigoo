from app.core.schemas import GovernanceDecision, GovernanceStatus
from app.services import governance


def test_create_request_appears_in_pending_and_audit_log():
    req = governance.create_request("run-1", "agent-1", "Reporting Agent", "some output", "reporting")
    assert req.status == GovernanceStatus.PENDING
    assert any(r.id == req.id for r in governance.list_pending())
    assert any(e.run_id == "run-1" for e in governance.audit_log_for("run-1"))


def test_decide_approve_removes_from_pending():
    req = governance.create_request("run-2", "agent-1", "Reporting Agent", "some output")
    governance.decide(req.id, GovernanceDecision.APPROVE, "tester")
    assert not any(r.id == req.id for r in governance.list_pending())
    assert governance.get_request(req.id).status == GovernanceStatus.APPROVED


def test_decide_modify_records_modified_output():
    req = governance.create_request("run-3", "agent-1", "Reporting Agent", "original")
    decided = governance.decide(req.id, GovernanceDecision.MODIFY, "tester", modified_output="corrected")
    assert decided.status == GovernanceStatus.MODIFIED
    assert decided.modified_output == "corrected"


def test_decide_reject_marks_rejected():
    req = governance.create_request("run-4", "agent-1", "Reporting Agent", "original")
    decided = governance.decide(req.id, GovernanceDecision.REJECT, "tester", notes="not good enough")
    assert decided.status == GovernanceStatus.REJECTED
    assert decided.decision_notes == "not good enough"


def test_decide_modify_records_diff_summary():
    req = governance.create_request("run-5", "agent-1", "Reporting Agent", "line one\nline two")
    decided = governance.decide(req.id, GovernanceDecision.MODIFY, "tester", modified_output="line one\nline three\nline four")
    assert decided.diff_summary
    assert "+" in decided.diff_summary and "-" in decided.diff_summary


def test_audit_log_for_unknown_run_is_empty_without_scanning():
    # Bloom filter fast-negative path: a run_id that never appeared in any
    # audit entry should short-circuit to an empty list.
    assert governance.audit_log_for("totally-unknown-run-id") == []


def test_audit_chain_verifies_clean():
    governance.create_request("chain-run", "agent-1", "Agent", "output")
    result = governance.verify_audit_chain()
    assert result["valid"] is True
    assert result["broken_at"] is None
    assert result["checked"] >= 1


def test_audit_chain_detects_tampering():
    governance.create_request("tamper-run", "agent-1", "Agent", "output")
    assert governance._audit_log, "expected at least one audit entry"
    governance._audit_log[-1].detail = "tampered content"
    result = governance.verify_audit_chain()
    assert result["valid"] is False
    assert result["broken_at"] == governance._audit_log[-1].id


def test_search_audit_log_finds_by_event_text():
    req = governance.create_request("search-run", "agent-1", "Reporting Agent", "output")
    governance.decide(req.id, GovernanceDecision.APPROVE, "tester")
    results = governance.search_audit_log("governance_approve")
    assert any(e.run_id == "search-run" for e in results)


def test_open_requests_at_includes_pending_request():
    req = governance.create_request("open-run", "agent-1", "Agent", "output")
    from app.core.utils import now_iso
    open_now = governance.open_requests_at(now_iso())
    assert any(r.id == req.id for r in open_now)


def test_archive_old_entries_evicts_from_hot_log_only():
    governance.create_request("archive-run", "agent-1", "Agent", "output")
    # Backdate only this test's own entries rather than using a real time
    # cutoff, which would also archive every other test's audit history
    # accumulated in the same session-shared in-memory log.
    for entry in governance._audit_log:
        if entry.run_id == "archive-run":
            entry.timestamp = "2000-01-01T00:00:00+00:00"
    before = len(governance._audit_log)

    archived = governance.archive_old_entries(older_than_days=90)
    assert archived >= 1
    assert len(governance._audit_log) == before - archived
    # The underlying SQLite table is untouched by archival.
    assert governance.audit_log_for("archive-run") == []
    from app.core import db as _db
    assert any(row for row in _db.doc_all("audit_log") if row["run_id"] == "archive-run")


def test_sample_audit_log_respects_k():
    for i in range(10):
        governance.create_request(f"sample-run-{i}", "agent-1", "Agent", "output")
    sample = governance.sample_audit_log(k=5)
    assert len(sample) == 5
