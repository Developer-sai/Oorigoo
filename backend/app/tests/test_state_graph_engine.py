import ast

from fastapi.testclient import TestClient

from app.core.schemas import AgentArchetype
from app.main import app
from app.services import bi_engine, state_graph_engine, workforce_generator

client = TestClient(app)

ENGINEERING_JD = """# Backend Engineer
## Responsibilities
- Debug production incidents and perform root cause analysis
- Patch security vulnerabilities and manage access control
"""


def _team():
    role = bi_engine.analyze_document("eng.md", ENGINEERING_JD)
    return workforce_generator.generate_workforce(role)


# ---------------------------------------------------------------------------
# build_archetype_state_graph / build_agent_state_graph
# ---------------------------------------------------------------------------

def test_every_archetype_produces_a_state_graph():
    for archetype in AgentArchetype:
        graph = state_graph_engine.build_archetype_state_graph(archetype)
        assert graph["nodes"], archetype
        assert graph["archetype"] == archetype.value


def test_generic_archetype_has_ten_states_in_sequence():
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.ANALYST)
    state_ids = [n["state_id"] for n in graph["nodes"]]
    assert state_ids == [
        "budget_gate", "context_retrieval", "context_sanitization", "tool_resolution",
        "skill_activation", "learning_retrieval", "prompt_synthesis", "model_inference",
        "output_verification", "state_emit",
    ]


def test_human_review_has_its_own_minimal_state_graph_not_the_generic_ten():
    # Human Review always requires_human_approval, so it also gets the
    # governance gate node -- but never the 10-state generic pipeline.
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.HUMAN_REVIEW)
    state_ids = [n["state_id"] for n in graph["nodes"]]
    assert state_ids == ["human_governance_gate", "pass_through", "state_emit"]


def test_output_verification_has_a_retry_edge_back_to_model_inference():
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.QUALITY)
    retry_edges = [e for e in graph["edges"] if e["kind"] == "retry"]
    assert len(retry_edges) == 1
    assert retry_edges[0]["source"].endswith(":output_verification")
    assert retry_edges[0]["target"].endswith(":model_inference")


def test_risk_gated_compliance_agent_gets_a_human_governance_gate_node():
    role = bi_engine.analyze_document(
        "high.md",
        "# Underwriter\n## Responsibilities\n- Review insurance policy applications\n"
        "## Risks\n- GDPR exposure\n- SOX violation\n- Regulatory penalty\n"
        "## Business Rules\n- Must escalate high-value claims\n- Must log every decision\n",
    )
    agent = workforce_generator.build_agent_for_archetype(
        AgentArchetype.COMPLIANCE, role, order=0, risk_gated_approval=True,
    )
    assert agent.requires_human_approval is True
    graph = state_graph_engine.build_agent_state_graph(agent, role)
    state_ids = [n["state_id"] for n in graph["nodes"]]
    assert state_ids[0] == "human_governance_gate"
    interrupt_edges = [e for e in graph["edges"] if e["kind"] == "interrupt"]
    assert len(interrupt_edges) == 1


def test_non_gated_analyst_agent_has_no_governance_gate_node():
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.ANALYST)
    state_ids = [n["state_id"] for n in graph["nodes"]]
    assert "human_governance_gate" not in state_ids


def test_nodes_carry_real_services_and_layout_coordinates():
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.RESEARCH)
    for node in graph["nodes"]:
        assert "x" in node and "y" in node
        assert isinstance(node["services"], list)
        assert node["handler_code"]


def test_allowed_tools_reflect_the_real_agent_harness():
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.SECURITY)
    assert "impact_analysis" in graph["allowed_tools"]
    graph = state_graph_engine.build_archetype_state_graph(AgentArchetype.REPORTING)
    assert "impact_analysis" not in graph["allowed_tools"]


# ---------------------------------------------------------------------------
# build_workforce_state_graph
# ---------------------------------------------------------------------------

def test_workforce_graph_includes_start_end_and_every_agent():
    team = _team()
    graph = state_graph_engine.build_workforce_state_graph(team)
    node_ids = {n["id"] for n in graph["nodes"]}
    assert "__start__" in node_ids and "__end__" in node_ids
    for agent in team.agents:
        assert agent.id in node_ids


def test_workforce_graph_marks_interrupt_before_human_review():
    team = _team()
    graph = state_graph_engine.build_workforce_state_graph(team)
    human_review = next(a for a in team.agents if a.archetype == AgentArchetype.HUMAN_REVIEW)
    assert human_review.id in graph["interrupt_before"]
    incoming = next(e for e in graph["edges"] if e["target"] == human_review.id)
    assert incoming["kind"] == "interrupt"


def test_workforce_graph_embeds_agent_graphs_by_default():
    team = _team()
    graph = state_graph_engine.build_workforce_state_graph(team)
    assert set(graph["agent_graphs"].keys()) == {a.id for a in team.agents}


def test_workforce_graph_can_skip_embedded_agent_graphs():
    team = _team()
    graph = state_graph_engine.build_workforce_state_graph(team, include_agent_graphs=False)
    assert graph["agent_graphs"] == {}


def test_empty_workforce_produces_empty_graph_not_a_crash():
    from app.core.schemas import BusinessRoleSchema, WorkforceTeam

    team = WorkforceTeam(name="Empty", source_role=BusinessRoleSchema(role_title="X"), agents=[])
    graph = state_graph_engine.build_workforce_state_graph(team)
    assert graph["nodes"] == [] and graph["edges"] == []


# ---------------------------------------------------------------------------
# Standalone LangGraph Python code export
# ---------------------------------------------------------------------------

def test_generated_code_parses_for_every_archetype():
    for archetype in AgentArchetype:
        agent = workforce_generator.build_agent_for_archetype(archetype, state_graph_engine._DEMO_ROLE, order=0)
        code = state_graph_engine.generate_agent_langgraph_code(agent)
        ast.parse(code)  # generate_agent_langgraph_code already self-checks; this re-verifies independently
        assert "StateGraph(GraphState)" in code
        assert agent.id in code or agent.name in code


def test_generated_code_embeds_dynamic_text_safely_via_repr():
    role = state_graph_engine._DEMO_ROLE.model_copy(
        update={"responsibilities": ['Handle "quoted" text and a\nnewline']}
    )
    agent = workforce_generator.build_agent_for_archetype(AgentArchetype.SPECIALIST, role, order=0)
    code = state_graph_engine.generate_agent_langgraph_code(agent)
    ast.parse(code)  # would raise SyntaxError if the quote/newline broke naive string interpolation


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def test_simulate_archetype_runs_all_ten_states_in_order():
    result = state_graph_engine.simulate_state_graph("archetype", "analyst")
    assert [s["state_id"] for s in result["steps"]] == [
        "budget_gate", "context_retrieval", "context_sanitization", "tool_resolution",
        "skill_activation", "learning_retrieval", "prompt_synthesis", "model_inference",
        "output_verification", "state_emit",
    ]
    assert result["final_output"]


def test_simulate_human_review_uses_its_minimal_two_state_flow():
    result = state_graph_engine.simulate_state_graph("archetype", "human_review")
    assert [s["state_id"] for s in result["steps"]] == ["pass_through", "state_emit"]


def test_simulate_unknown_agent_id_raises_value_error():
    try:
        state_graph_engine.simulate_state_graph("agent", "does-not-exist")
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_simulate_unsupported_entity_type_raises_value_error():
    try:
        state_graph_engine.simulate_state_graph("bogus", "analyst")
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_simulate_real_agent_from_a_generated_team():
    team = _team()
    analyst = next(a for a in team.agents if a.archetype == AgentArchetype.ANALYST)
    result = state_graph_engine.simulate_state_graph("agent", analyst.id)
    assert result["agent_name"] == analyst.name
    assert result["steps"][-1]["state_id"] == "state_emit"


def test_simulate_never_calls_a_billed_provider(monkeypatch):
    from app.core import config

    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    result = state_graph_engine.simulate_state_graph("archetype", "analyst")
    inference_step = next(s for s in result["steps"] if s["state_id"] == "model_inference")
    assert "skipped" in inference_step["note"]
    assert "billed provider" in inference_step["note"]


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

def test_workforce_state_graph_endpoint(auth_headers):
    team = _team()
    resp = client.get(f"/api/state-graphs/workforces/{team.id}", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["team_id"] == team.id
    assert len(body["agent_graphs"]) == len(team.agents)


def test_workforce_state_graph_endpoint_404_for_unknown_team(auth_headers):
    resp = client.get("/api/state-graphs/workforces/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_agent_state_graph_endpoint(auth_headers):
    team = _team()
    agent = team.agents[0]
    resp = client.get(f"/api/state-graphs/workforces/{team.id}/agents/{agent.id}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["agent_id"] == agent.id


def test_agent_state_graph_endpoint_404_for_unknown_agent(auth_headers):
    team = _team()
    resp = client.get(f"/api/state-graphs/workforces/{team.id}/agents/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_archetype_state_graph_endpoint(auth_headers):
    resp = client.get("/api/state-graphs/archetypes/analyst", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["archetype"] == "analyst"


def test_archetype_state_graph_endpoint_404_for_unknown_archetype(auth_headers):
    resp = client.get("/api/state-graphs/archetypes/not-a-real-archetype", headers=auth_headers)
    assert resp.status_code == 404


def test_agent_code_export_endpoint_returns_valid_python(auth_headers):
    team = _team()
    agent = team.agents[0]
    resp = client.get(f"/api/state-graphs/workforces/{team.id}/agents/{agent.id}/code", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/x-python")
    ast.parse(resp.text)


def test_archetype_code_export_endpoint_returns_valid_python(auth_headers):
    resp = client.get("/api/state-graphs/archetypes/analyst/code", headers=auth_headers)
    assert resp.status_code == 200
    ast.parse(resp.text)


def test_simulate_endpoint(auth_headers):
    resp = client.post(
        "/api/state-graphs/simulate",
        headers=auth_headers,
        json={"entity_type": "archetype", "entity_id": "analyst"},
    )
    assert resp.status_code == 200
    assert resp.json()["steps"]


def test_simulate_endpoint_404_for_unknown_agent(auth_headers):
    resp = client.post(
        "/api/state-graphs/simulate",
        headers=auth_headers,
        json={"entity_type": "agent", "entity_id": "does-not-exist"},
    )
    assert resp.status_code == 404


def test_state_graph_endpoints_require_auth():
    assert client.get("/api/state-graphs/archetypes/analyst").status_code == 401
    assert client.post("/api/state-graphs/simulate", json={"entity_type": "archetype", "entity_id": "analyst"}).status_code == 401
