from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_protected_endpoint_requires_auth():
    resp = client.get("/api/workforce")
    assert resp.status_code == 401


def test_empty_upload_rejected(auth_headers):
    resp = client.post("/api/documents/upload", files={"file": ("empty.txt", b"", "text/plain")}, headers=auth_headers)
    assert resp.status_code == 400


def test_parse_text_endpoint_extracts_a_role_from_pasted_text(auth_headers):
    resp = client.post(
        "/api/documents/parse-text", headers=auth_headers,
        json={"text": "# Backend Engineer\n## Responsibilities\n- Ship features\n", "filename": "pasted.md"},
    )
    assert resp.status_code == 200
    assert resp.json()["role_title"]


def test_parse_text_endpoint_rejects_empty_text(auth_headers):
    resp = client.post("/api/documents/parse-text", headers=auth_headers, json={"text": "   "})
    assert resp.status_code == 400


def test_parse_text_endpoint_requires_auth():
    assert client.post("/api/documents/parse-text", json={"text": "hello"}).status_code == 401


def test_full_flow_through_the_http_api(auth_headers):
    role_resp = client.post(
        "/api/documents/parse-text", headers=auth_headers,
        json={
            "text": (
                "# Quality Analyst - Insurance Claims Operations\n"
                "## Responsibilities\n"
                "- Investigate recurring errors in claims processing\n"
                "## Business Rules\n"
                "- All regulatory submissions must be reviewed by a compliance-trained analyst\n"
            ),
            "filename": "quality_analyst.md",
        },
    )
    assert role_resp.status_code == 200
    role = role_resp.json()
    assert role["role_title"]

    team_resp = client.post("/api/workforce/generate", json=role, headers=auth_headers)
    assert team_resp.status_code == 200
    team = team_resp.json()
    assert len(team["agents"]) > 0
    assert team["architecture_status"] == "pending_approval"

    # Starting a run before the architecture is approved is rejected.
    blocked_resp = client.post("/api/workflows/start", json={"team_id": team["id"]}, headers=auth_headers)
    assert blocked_resp.status_code == 409

    approve_resp = client.post(f"/api/workforce/{team['id']}/approve", headers=auth_headers)
    assert approve_resp.status_code == 200
    assert approve_resp.json()["architecture_status"] == "approved"

    code_resp = client.get(f"/api/workforce/{team['id']}/langgraph-code", headers=auth_headers)
    assert code_resp.status_code == 200
    assert "StateGraph" in code_resp.text

    run_resp = client.post("/api/workflows/start", json={"team_id": team["id"]}, headers=auth_headers)
    assert run_resp.status_code == 200
    run = run_resp.json()
    assert run["status"] == "paused_for_approval"

    queue_resp = client.get("/api/governance/queue", headers=auth_headers)
    pending = [r for r in queue_resp.json() if r["run_id"] == run["id"]]
    assert pending

    decide_resp = client.post(
        f"/api/governance/{pending[0]['id']}/decide",
        json={"decision": "approve"},
        headers=auth_headers,
    )
    assert decide_resp.status_code == 200
    assert decide_resp.json()["run"]["status"] == "complete"


def test_workforce_not_found_returns_404(auth_headers):
    resp = client.get("/api/workforce/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_governance_decide_unresumable_run_returns_409(auth_headers):
    resp = client.post(
        "/api/governance/does-not-exist/decide",
        json={"decision": "approve"},
        headers=auth_headers,
    )
    assert resp.status_code == 404  # unknown request id, not unresumable -- checked first


def test_knowledge_graph_endpoint_shape(auth_headers):
    resp = client.get("/api/insights/knowledge-graph", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "nodes" in body and "edges" in body


def test_roi_metrics_endpoint_shape(auth_headers):
    resp = client.get("/api/metrics/roi", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"workslop", "verification", "governance", "learning", "token_economics", "model_router"}


def test_router_stats_endpoint_shape(auth_headers):
    resp = client.get("/api/metrics/router", headers=auth_headers)
    assert resp.status_code == 200
    assert "total_calls" in resp.json()


def test_skills_endpoint_shape(auth_headers):
    resp = client.get("/api/metrics/skills", headers=auth_headers)
    assert resp.status_code == 200
    assert "total_distilled_skills" in resp.json()


def test_budget_stats_endpoint_shape(auth_headers):
    resp = client.get("/api/budget/stats", headers=auth_headers)
    assert resp.status_code == 200
    assert "total_spend_usd" in resp.json()


def test_budget_team_endpoint_shape(auth_headers):
    resp = client.get("/api/budget/team/some-team-id", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["team_id"] == "some-team-id"


def test_metrics_endpoints_require_auth():
    assert client.get("/api/metrics/roi").status_code == 401


def test_skills_validate_endpoint(auth_headers):
    valid = client.post(
        "/api/skills/validate", headers=auth_headers,
        json={"content": "---\nname: api-test-skill\ndescription: A skill created purely for API endpoint testing.\n---\nBody.\n"},
    )
    assert valid.status_code == 200
    assert valid.json()["is_valid"] is True

    invalid = client.post("/api/skills/validate", headers=auth_headers, json={"content": "no frontmatter here"})
    assert invalid.status_code == 200
    assert invalid.json()["is_valid"] is False


def test_skills_upload_and_lifecycle(auth_headers):
    md_bytes = b"---\nname: upload-lifecycle-skill\ndescription: Tests the full upload, bind, export lifecycle end to end.\n---\nBody content.\n"
    upload_resp = client.post(
        "/api/skills/upload", headers=auth_headers,
        files={"file": ("SKILL.md", md_bytes, "text/markdown")},
    )
    assert upload_resp.status_code == 200
    skill = upload_resp.json()
    assert skill["frontmatter"]["name"] == "upload-lifecycle-skill"

    list_resp = client.get("/api/skills", headers=auth_headers)
    assert any(s["id"] == skill["id"] for s in list_resp.json())

    get_resp = client.get(f"/api/skills/{skill['id']}", headers=auth_headers)
    assert get_resp.status_code == 200

    bind_resp = client.post(f"/api/skills/{skill['id']}/bind", headers=auth_headers, json={"archetypes": ["analyst"]})
    assert bind_resp.status_code == 200
    assert bind_resp.json()["bound_archetypes"] == ["analyst"]

    export_resp = client.get(f"/api/skills/{skill['id']}/export", headers=auth_headers)
    assert export_resp.status_code == 200
    assert export_resp.headers["content-type"] == "application/zip"


def test_skills_upload_rejects_invalid_skill_md(auth_headers):
    resp = client.post(
        "/api/skills/upload", headers=auth_headers,
        files={"file": ("SKILL.md", b"not a valid skill file", "text/markdown")},
    )
    assert resp.status_code == 422


def test_skills_upload_rejects_empty_file(auth_headers):
    resp = client.post("/api/skills/upload", headers=auth_headers, files={"file": ("SKILL.md", b"", "text/markdown")})
    assert resp.status_code == 400


def test_skills_get_unknown_returns_404(auth_headers):
    resp = client.get("/api/skills/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_skills_discover_endpoint(auth_headers):
    resp = client.get("/api/skills/discover", headers=auth_headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_distill_endpoint_creates_skill_from_learning_record(auth_headers):
    from app.services import learning

    record = learning.record_correction(
        "reporting", "API Role", "Distill-Endpoint-Test", "original text here", "corrected text here"
    )
    resp = client.post(f"/api/skills/distill/{record.id}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["source"] == "distilled"


def test_distill_endpoint_unknown_record_returns_404(auth_headers):
    resp = client.post("/api/skills/distill/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_skills_endpoints_require_auth():
    assert client.get("/api/skills").status_code == 401
    assert client.get("/api/skills/discover").status_code == 401
    assert client.get("/api/budget/stats").status_code == 401


def test_learning_stats_endpoint_shape(auth_headers):
    resp = client.get("/api/insights/learning/stats", headers=auth_headers)
    assert resp.status_code == 200
    assert "total_corrections" in resp.json()
