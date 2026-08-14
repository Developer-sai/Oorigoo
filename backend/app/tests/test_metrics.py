from app.core.schemas import GovernanceDecision
from app.services import governance, metrics, output_verifier


def test_get_roi_metrics_shape():
    result = metrics.get_roi_metrics()
    assert set(result.keys()) == {
        "workslop", "verification", "governance", "learning", "token_economics", "model_router",
    }
    assert "estimated_cost_saved_usd" in result["workslop"]
    assert "note" in result["workslop"]


def test_workslop_intercepted_count_reflects_modify_and_reject_decisions():
    before = metrics.get_roi_metrics()["workslop"]["intercepted_count"]

    req1 = governance.create_request("metrics-run-1", "agent-1", "Agent", "output")
    governance.decide(req1.id, GovernanceDecision.MODIFY, "tester", modified_output="fixed")
    req2 = governance.create_request("metrics-run-2", "agent-1", "Agent", "output")
    governance.decide(req2.id, GovernanceDecision.REJECT, "tester")
    req3 = governance.create_request("metrics-run-3", "agent-1", "Agent", "output")
    governance.decide(req3.id, GovernanceDecision.APPROVE, "tester")  # not intercepted -- nothing to fix

    after = metrics.get_roi_metrics()["workslop"]["intercepted_count"]
    assert after == before + 2  # MODIFY + REJECT count; APPROVE does not


def test_verification_pass_rate_reflects_recorded_results():
    before = output_verifier.get_stats()["total_checks"]
    output_verifier.record(output_verifier.verify("A perfectly fine, complete piece of output text."))
    output_verifier.record(output_verifier.verify(""))
    after_stats = output_verifier.get_stats()
    assert after_stats["total_checks"] == before + 2
    assert 0.0 <= after_stats["pass_rate"] <= 1.0
