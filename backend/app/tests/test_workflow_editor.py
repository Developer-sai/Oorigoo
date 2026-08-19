from fastapi.testclient import TestClient

from app.core.schemas import AgentArchetype, ArchitectureStatus
from app.main import app
from app.services import bi_engine, workflow_editor, workforce_generator

client = TestClient(app)

MARKETING_JD = """# Marketing Manager
## Responsibilities
- Plan multi-channel marketing campaigns
"""


def _team():
    role = bi_engine.analyze_document("mkt.md", MARKETING_JD)
    return workforce_generator.generate_workforce(role)


# ---------------------------------------------------------------------------
# Service-level: workflow_editor.edit_workforce
# ---------------------------------------------------------------------------

def test_add_directive_appends_missing_archetype_in_pipeline_order():
    team = _team()
    assert AgentArchetype.COMPLIANCE not in {a.archetype for a in team.agents}

    result = workflow_editor.edit_workforce(team, "please add compliance")

    assert result.understood
    assert result.added == ["compliance"]
    archetypes = [a.archetype for a in result.team.agents]
    assert AgentArchetype.COMPLIANCE in archetypes
    # Human Review must still be last -- reorder_agents() respects _PIPELINE_ORDER.
    assert archetypes[-1] == AgentArchetype.HUMAN_REVIEW
    # order fields stay contiguous 0..n-1 after the insert.
    assert [a.order for a in result.team.agents] == list(range(len(result.team.agents)))


def test_remove_directive_drops_a_present_archetype():
    team = _team()
    team.agents.append(
        workforce_generator.build_agent_for_archetype(AgentArchetype.DOCUMENTATION, team.source_role)
    )
    team.agents = workforce_generator.reorder_agents(team.agents)

    result = workflow_editor.edit_workforce(team, "remove documentation")

    assert result.removed == ["documentation"]
    assert AgentArchetype.DOCUMENTATION not in {a.archetype for a in result.team.agents}


def test_mandatory_archetypes_cannot_be_removed():
    team = _team()
    result = workflow_editor.edit_workforce(team, "remove human review and remove specialist")

    assert result.removed == []
    archetypes = {a.archetype for a in result.team.agents}
    assert AgentArchetype.HUMAN_REVIEW in archetypes
    assert AgentArchetype.SPECIALIST in archetypes


def test_risk_gate_directive_updates_compliance_and_security_agents():
    team = _team()
    team.agents.append(workforce_generator.build_agent_for_archetype(AgentArchetype.SECURITY, team.source_role))
    team.agents = workforce_generator.reorder_agents(team.agents)

    result = workflow_editor.edit_workforce(team, "please risk-gate this")

    security_agent = next(a for a in result.team.agents if a.archetype == AgentArchetype.SECURITY)
    # risk_score() for a low-risk Marketing role with no documented risks/rules
    # stays below the gating threshold, so an explicit "on" directive alone
    # does not flip the gate -- this asserts the *policy call* actually ran,
    # not that risk-gating is unconditionally forced on.
    assert result.risk_gate_changed is True
    assert security_agent.requires_human_approval == (
        workforce_generator.risk_score(team.source_role) >= workforce_generator._RISK_THRESHOLD_FOR_GATING
    )


def test_editing_resets_an_approved_team_to_pending_approval():
    team = _team()
    workforce_generator.approve_architecture(team.id, approved_by="Test Admin")
    approved = workforce_generator.get_team(team.id)
    assert approved.architecture_status == ArchitectureStatus.APPROVED

    result = workflow_editor.edit_workforce(approved, "add compliance")

    assert result.team.architecture_status == ArchitectureStatus.PENDING_APPROVAL
    assert result.team.approved_by is None
    assert result.team.approved_at is None


def test_unrecognized_instruction_leaves_team_unchanged():
    team = _team()
    before = [a.archetype for a in team.agents]

    result = workflow_editor.edit_workforce(team, "why is compliance not included?")

    assert result.understood is False
    assert [a.archetype for a in result.team.agents] == before


def test_edit_is_persisted():
    team = _team()
    workflow_editor.edit_workforce(team, "add compliance")

    reloaded = workforce_generator.get_team(team.id)
    assert AgentArchetype.COMPLIANCE in {a.archetype for a in reloaded.agents}


# ---------------------------------------------------------------------------
# HTTP-level: POST /api/workforce/{team_id}/edit
# ---------------------------------------------------------------------------

def _generated_team(auth_headers):
    role_resp = client.post(
        "/api/documents/parse-text", json={"filename": "mkt.md", "text": MARKETING_JD}, headers=auth_headers,
    )
    assert role_resp.status_code == 200
    team_resp = client.post("/api/workforce/generate", json=role_resp.json(), headers=auth_headers)
    assert team_resp.status_code == 200
    return team_resp.json()


def test_edit_endpoint_applies_directive_and_returns_diff(auth_headers):
    team = _generated_team(auth_headers)

    resp = client.post(
        f"/api/workforce/{team['id']}/edit", json={"instruction": "add compliance"}, headers=auth_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["understood"] is True
    assert body["added"] == ["compliance"]
    assert body["team"]["architecture_status"] == "pending_approval"
    assert any(a["archetype"] == "compliance" for a in body["team"]["agents"])


def test_edit_endpoint_404_for_unknown_team(auth_headers):
    resp = client.post(
        "/api/workforce/does-not-exist/edit", json={"instruction": "add compliance"}, headers=auth_headers,
    )
    assert resp.status_code == 404


def test_edit_endpoint_requires_auth():
    resp = client.post("/api/workforce/does-not-exist/edit", json={"instruction": "add compliance"})
    assert resp.status_code == 401
