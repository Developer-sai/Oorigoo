from fastapi.testclient import TestClient

from app.main import app
from app.services import bi_engine, readiness_scorer, workforce_generator

client = TestClient(app)


def _role(text, name="role.md"):
    return bi_engine.analyze_document(name, text)


def test_score_is_deterministic_across_repeated_calls():
    role = _role("# Role X\n## Responsibilities\n- Do a thing\n- Do another thing\n")
    team = workforce_generator.generate_workforce(role)
    first = readiness_scorer.score_workforce(team)
    second = readiness_scorer.score_workforce(team)
    assert first.model_dump() == second.model_dump()


def test_total_is_sum_of_four_pillars_capped_at_100():
    role = _role("# Role X\n## Responsibilities\n- Do a thing\n- Do another thing\n")
    team = workforce_generator.generate_workforce(role)
    score = readiness_scorer.score_workforce(team)
    expected = round(score.role_fit.score + score.security.score + score.operational.score + score.economics.score, 1)
    assert score.total == expected
    assert 0 <= score.total <= 100


def test_low_risk_role_does_not_require_compliance_or_security_for_full_security_score():
    role = _role("# Marketing Manager\n## Responsibilities\n- Plan multi-channel marketing campaigns\n")
    team = workforce_generator.generate_workforce(role)
    score = readiness_scorer.score_workforce(team)
    assert score.security.score >= 20  # not penalized for lacking gates it doesn't need


def test_high_risk_role_missing_compliance_and_security_scores_low_on_security():
    from app.core.schemas import AgentArchetype

    role = _role(
        "# Underwriter\n## Responsibilities\n- Review insurance policy applications\n"
        "## Risks\n- GDPR exposure\n- SOX violation\n- Regulatory penalty\n"
        "## Business Rules\n- Must escalate high-value claims\n- Must log every decision\n"
    )
    assert workforce_generator.risk_score(role) >= 0.5
    team = workforce_generator.generate_workforce(
        role, forced_exclude=[AgentArchetype.COMPLIANCE, AgentArchetype.SECURITY],
    )
    archetypes = {a.archetype.value for a in team.agents}
    assert "compliance" not in archetypes and "security" not in archetypes
    score = readiness_scorer.score_workforce(team)
    assert score.security.score <= 5
    assert score.deployment_ready is False


def test_high_risk_role_with_both_gates_scores_full_security():
    from app.core.schemas import AgentArchetype

    role = _role(
        "# Underwriter\n## Responsibilities\n- Review insurance policy applications\n"
        "## Risks\n- GDPR exposure\n- SOX violation\n- Regulatory penalty\n"
        "## Business Rules\n- Must escalate high-value claims\n- Must log every decision\n"
    )
    team = workforce_generator.generate_workforce(
        role, forced_include=[AgentArchetype.COMPLIANCE, AgentArchetype.SECURITY],
    )
    score = readiness_scorer.score_workforce(team)
    assert score.security.score == 25.0


def test_operational_score_reflects_pipeline_ending_in_human_review():
    role = _role("# Role X\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)
    score = readiness_scorer.score_workforce(team)
    assert score.operational.score >= 20  # well-formed order + ends in human review


def test_economics_score_zero_for_role_with_no_responsibilities_or_tasks():
    role = _role("# Empty Role\n")
    team = workforce_generator.generate_workforce(role)
    score = readiness_scorer.score_workforce(team)
    assert team.estimated_hours_saved_per_week == 0
    assert score.economics.score == 0.0


def test_deployment_ready_true_for_solid_low_risk_role():
    role = _role(
        "# Data Analyst\n## Responsibilities\n- Build dashboards\n- Analyze trends\n## KPIs\n- Report accuracy\n"
    )
    team = workforce_generator.generate_workforce(role)
    score = readiness_scorer.score_workforce(team)
    assert score.deployment_ready is True


def test_readiness_endpoint(auth_headers):
    role_payload = _role("# Role X\n## Responsibilities\n- Do a thing\n").model_dump(mode="json")
    gen_resp = client.post("/api/workforce/generate", headers=auth_headers, json=role_payload)
    team_id = gen_resp.json()["id"]

    resp = client.get(f"/api/workforce/{team_id}/readiness", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["team_id"] == team_id
    assert "role_fit" in body and "security" in body and "operational" in body and "economics" in body


def test_readiness_endpoint_404_for_unknown_team(auth_headers):
    resp = client.get("/api/workforce/does-not-exist/readiness", headers=auth_headers)
    assert resp.status_code == 404


def test_readiness_endpoint_requires_auth():
    assert client.get("/api/workforce/some-team-id/readiness").status_code == 401
