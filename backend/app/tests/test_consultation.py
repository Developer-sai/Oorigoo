from fastapi.testclient import TestClient

from app.core.schemas import AgentArchetype
from app.main import app
from app.services import bi_engine, consultation, workforce_generator

client = TestClient(app)

ENGINEERING_JD = """# Backend Engineer
## Responsibilities
- Debug production incidents and perform root cause analysis
"""

MARKETING_JD = """# Marketing Manager
## Responsibilities
- Plan multi-channel marketing campaigns
"""


def _role(text=MARKETING_JD, name="mkt.md"):
    return bi_engine.analyze_document(name, text)


# ---------------------------------------------------------------------------
# Directive parsing (pure, deterministic)
# ---------------------------------------------------------------------------

def test_parse_directives_add():
    includes, excludes, risk, _notes = consultation._parse_directives("please add compliance and add security")
    assert set(includes) == {AgentArchetype.COMPLIANCE, AgentArchetype.SECURITY}
    assert excludes == []
    assert risk is None


def test_parse_directives_remove():
    includes, excludes, _risk, _notes = consultation._parse_directives("exclude documentation, skip reporting")
    assert set(excludes) == {AgentArchetype.DOCUMENTATION, AgentArchetype.REPORTING}
    assert includes == []


def test_parse_directives_mandatory_archetype_exclusion_is_noted_not_silently_dropped():
    _includes, excludes, _risk, notes = consultation._parse_directives("exclude human review")
    assert AgentArchetype.HUMAN_REVIEW in excludes  # parsed...
    assert any("mandatory" in n for n in notes)      # ...but flagged as non-applicable


def test_parse_directives_risk_gate_on_and_off():
    _, _, risk_on, _ = consultation._parse_directives("please risk-gate this")
    assert risk_on is True
    _, _, risk_off, _ = consultation._parse_directives("no risk gate needed")
    assert risk_off is False


def test_parse_directives_plain_question_has_no_directives():
    includes, excludes, risk, notes = consultation._parse_directives("why is compliance not included?")
    assert includes == [] and excludes == [] and risk is None and notes == []


# ---------------------------------------------------------------------------
# Session lifecycle (service layer)
# ---------------------------------------------------------------------------

def test_start_session_opens_with_a_projected_roster():
    role = _role()
    session = consultation.start_session(role)
    assert session.messages[0].role.value == "agent"
    assert "specialist" in session.messages[0].content


def test_mandatory_exclusion_never_actually_removes_specialist_or_human_review():
    role = _role()
    session = consultation.start_session(role)
    consultation.send_message(session.id, "exclude specialist and exclude human review")
    assert AgentArchetype.SPECIALIST not in session.preferences.forced_exclude
    assert AgentArchetype.HUMAN_REVIEW not in session.preferences.forced_exclude


def test_add_compliance_actually_changes_the_projected_roster_for_a_role_that_would_not_trigger_it():
    role = _role(MARKETING_JD)
    baseline = workforce_generator.preview_archetypes(role)
    assert AgentArchetype.COMPLIANCE not in baseline

    session = consultation.start_session(role)
    consultation.send_message(session.id, "add compliance please")
    assert AgentArchetype.COMPLIANCE in session.preferences.forced_include
    updated = workforce_generator.preview_archetypes(
        role, forced_include=session.preferences.forced_include, forced_exclude=session.preferences.forced_exclude,
    )
    assert AgentArchetype.COMPLIANCE in updated


def test_include_then_exclude_same_archetype_leaves_it_excluded_last_directive_wins():
    role = _role()
    session = consultation.start_session(role)
    consultation.send_message(session.id, "add security")
    consultation.send_message(session.id, "actually exclude security")
    assert AgentArchetype.SECURITY not in session.preferences.forced_include
    assert AgentArchetype.SECURITY in session.preferences.forced_exclude


def test_resolve_session_marks_resolved_and_blocks_further_messages():
    role = _role()
    session = consultation.start_session(role)
    resolved = consultation.resolve_session(session.id)
    assert resolved.resolved is True
    assert consultation.send_message(session.id, "add compliance") is None


def test_get_session_returns_none_for_unknown_id():
    assert consultation.get_session("does-not-exist") is None


def test_send_message_returns_none_for_unknown_session():
    assert consultation.send_message("does-not-exist", "hi") is None


# ---------------------------------------------------------------------------
# generate_workforce() actually honors resolved preferences end-to-end
# ---------------------------------------------------------------------------

def test_resolved_consultation_preferences_flow_into_generated_workforce():
    role = _role(MARKETING_JD)
    session = consultation.start_session(role)
    consultation.send_message(session.id, "add compliance and risk-gate it")
    consultation.resolve_session(session.id)

    team = workforce_generator.generate_workforce(
        role, risk_gated_approval=session.preferences.risk_gated_approval,
        forced_include=session.preferences.forced_include, forced_exclude=session.preferences.forced_exclude,
    )
    archetypes = {a.archetype for a in team.agents}
    assert AgentArchetype.COMPLIANCE in archetypes


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

def test_consultation_endpoints_full_flow(auth_headers):
    role = _role().model_dump(mode="json")

    start_resp = client.post("/api/consultation/start", headers=auth_headers, json=role)
    assert start_resp.status_code == 200
    session_id = start_resp.json()["id"]

    msg_resp = client.post(
        f"/api/consultation/{session_id}/message", headers=auth_headers, json={"message": "add compliance"},
    )
    assert msg_resp.status_code == 200
    assert "compliance" in msg_resp.json()["preferences"]["forced_include"]

    get_resp = client.get(f"/api/consultation/{session_id}", headers=auth_headers)
    assert get_resp.status_code == 200

    resolve_resp = client.post(f"/api/consultation/{session_id}/resolve", headers=auth_headers)
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["resolved"] is True


def test_consultation_message_endpoint_404_for_unknown_session(auth_headers):
    resp = client.post("/api/consultation/does-not-exist/message", headers=auth_headers, json={"message": "hi"})
    assert resp.status_code == 404


def test_consultation_message_endpoint_rejects_empty_message(auth_headers):
    role = _role().model_dump(mode="json")
    start_resp = client.post("/api/consultation/start", headers=auth_headers, json=role)
    session_id = start_resp.json()["id"]
    resp = client.post(f"/api/consultation/{session_id}/message", headers=auth_headers, json={"message": "   "})
    assert resp.status_code == 400


def test_consultation_endpoints_require_auth():
    assert client.post("/api/consultation/start", json=_role().model_dump(mode="json")).status_code == 401


def test_generate_workforce_endpoint_applies_resolved_consultation_session(auth_headers):
    role = _role(MARKETING_JD).model_dump(mode="json")
    start_resp = client.post("/api/consultation/start", headers=auth_headers, json=role)
    session_id = start_resp.json()["id"]
    client.post(f"/api/consultation/{session_id}/message", headers=auth_headers, json={"message": "add security"})
    client.post(f"/api/consultation/{session_id}/resolve", headers=auth_headers)

    gen_resp = client.post(
        f"/api/workforce/generate?consultation_session_id={session_id}", headers=auth_headers, json=role,
    )
    assert gen_resp.status_code == 200
    archetypes = {a["archetype"] for a in gen_resp.json()["agents"]}
    assert "security" in archetypes


def test_generate_workforce_endpoint_404_for_unknown_consultation_session(auth_headers):
    role = _role().model_dump(mode="json")
    resp = client.post(
        "/api/workforce/generate?consultation_session_id=does-not-exist", headers=auth_headers, json=role,
    )
    assert resp.status_code == 404
