from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _plan(auth_headers, prompt="Customer support ticket triage with escalation", industry="Technology"):
    resp = client.post(
        "/api/dsl/plan-from-prompt", json={"prompt": prompt, "industry": industry}, headers=auth_headers,
    )
    assert resp.status_code == 200
    return resp.json()


# ---------------------------------------------------------------------------
# Auth gate
# ---------------------------------------------------------------------------

def test_dsl_endpoints_require_auth():
    resp = client.get("/api/dsl")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Templates & deep research
# ---------------------------------------------------------------------------

def test_list_templates_returns_all_seven_departments(auth_headers):
    resp = client.get("/api/dsl/templates", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 7
    assert {t["category"] for t in body} == {
        "Customer Support", "Sales", "DevOps", "Finance", "HR", "Legal", "Research",
    }


def test_deep_research_endpoint_reports_unavailable_by_default(auth_headers):
    resp = client.post(
        "/api/dsl/deep-research", json={"role_title": "Support Lead", "industry": "Technology"}, headers=auth_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False


# ---------------------------------------------------------------------------
# Plan -> get -> list
# ---------------------------------------------------------------------------

def test_plan_from_prompt_returns_a_valid_dsl(auth_headers):
    body = _plan(auth_headers)
    assert body["validation"]["is_valid"] is True
    assert body["dsl"]["category"] == "Customer Support"
    assert len(body["dsl"]["nodes"]) > 0


def test_get_dsl_by_id_round_trips(auth_headers):
    planned = _plan(auth_headers)
    dsl_id = planned["dsl"]["id"]

    resp = client.get(f"/api/dsl/{dsl_id}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == dsl_id


def test_get_unknown_dsl_404s(auth_headers):
    resp = client.get("/api/dsl/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_list_dsls_includes_a_freshly_planned_one(auth_headers):
    planned = _plan(auth_headers)
    resp = client.get("/api/dsl", headers=auth_headers)
    assert resp.status_code == 200
    assert any(d["id"] == planned["dsl"]["id"] for d in resp.json())


# ---------------------------------------------------------------------------
# Conversational edit
# ---------------------------------------------------------------------------

def test_edit_endpoint_applies_a_directive_and_persists_it(auth_headers):
    planned = _plan(auth_headers)
    dsl_id = planned["dsl"]["id"]

    resp = client.post(
        f"/api/dsl/{dsl_id}/edit", json={"instruction": "Add a critic node after draft response"}, headers=auth_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["diff"]["understood"] is True
    assert body["validation"]["is_valid"] is True

    reloaded = client.get(f"/api/dsl/{dsl_id}", headers=auth_headers).json()
    assert len(reloaded["nodes"]) == len(planned["dsl"]["nodes"]) + 1


def test_edit_endpoint_unrecognized_instruction_returns_understood_false(auth_headers):
    planned = _plan(auth_headers)
    resp = client.post(
        f"/api/dsl/{planned['dsl']['id']}/edit", json={"instruction": "why is this shaped this way?"}, headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["diff"]["understood"] is False


def test_edit_endpoint_404s_for_unknown_dsl(auth_headers):
    resp = client.post("/api/dsl/does-not-exist/edit", json={"instruction": "add a node"}, headers=auth_headers)
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Validate & state-graph
# ---------------------------------------------------------------------------

def test_validate_endpoint_reports_valid_for_a_fresh_plan(auth_headers):
    planned = _plan(auth_headers)
    resp = client.get(f"/api/dsl/{planned['dsl']['id']}/validate", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["is_valid"] is True


def test_state_graph_endpoint_returns_canvas_compatible_shape(auth_headers):
    planned = _plan(auth_headers)
    resp = client.get(f"/api/dsl/{planned['dsl']['id']}/state-graph", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "__start__" in {n["id"] for n in body["nodes"]}
    assert any(e["kind"] == "conditional" for e in body["edges"])


# ---------------------------------------------------------------------------
# Run / resume
# ---------------------------------------------------------------------------

def test_run_then_resume_completes_the_workflow(auth_headers):
    planned = _plan(auth_headers)
    dsl_id = planned["dsl"]["id"]

    run_resp = client.post(f"/api/dsl/{dsl_id}/run", json={"seed_state": {"ticket": "Cannot log in"}}, headers=auth_headers)
    assert run_resp.status_code == 200
    run_body = run_resp.json()
    assert run_body["status"] == "paused"
    assert run_body["next"] == ["human_review"]

    resume_resp = client.post(
        f"/api/dsl/{dsl_id}/resume", json={"thread_id": run_body["thread_id"]}, headers=auth_headers,
    )
    assert resume_resp.status_code == 200
    assert resume_resp.json()["status"] == "complete"


def test_resume_without_a_paused_run_returns_409(auth_headers):
    planned = _plan(auth_headers)
    resp = client.post(
        f"/api/dsl/{planned['dsl']['id']}/resume", json={"thread_id": "never-ran"}, headers=auth_headers,
    )
    assert resp.status_code == 409


def test_run_404s_for_unknown_dsl(auth_headers):
    resp = client.post("/api/dsl/does-not-exist/run", json={"seed_state": {}}, headers=auth_headers)
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Export code / ZIP
# ---------------------------------------------------------------------------

def test_export_code_returns_runnable_python(auth_headers):
    planned = _plan(auth_headers)
    resp = client.get(f"/api/dsl/{planned['dsl']['id']}/export-code", headers=auth_headers)
    assert resp.status_code == 200
    assert "StateGraph" in resp.text
    assert "add_conditional_edges" in resp.text


def test_export_zip_returns_a_zip_file(auth_headers):
    planned = _plan(auth_headers)
    resp = client.get(f"/api/dsl/{planned['dsl']['id']}/export-zip", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"


# ---------------------------------------------------------------------------
# Compile to WorkforceTeam
# ---------------------------------------------------------------------------

def test_compile_to_workforce_creates_a_pending_approval_team(auth_headers):
    planned = _plan(auth_headers)
    resp = client.post(f"/api/dsl/{planned['dsl']['id']}/compile-to-workforce", headers=auth_headers)
    assert resp.status_code == 200
    team = resp.json()
    assert team["architecture_status"] == "pending_approval"
    assert len(team["agents"]) == len(planned["dsl"]["nodes"])

    # The compiled team is a real, independently gettable WorkforceTeam --
    # registered through the normal workforce_generator lifecycle.
    fetched = client.get(f"/api/workforce/{team['id']}", headers=auth_headers)
    assert fetched.status_code == 200


def test_compile_to_workforce_404s_for_unknown_dsl(auth_headers):
    resp = client.post("/api/dsl/does-not-exist/compile-to-workforce", headers=auth_headers)
    assert resp.status_code == 404
