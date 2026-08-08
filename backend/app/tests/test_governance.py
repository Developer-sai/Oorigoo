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
