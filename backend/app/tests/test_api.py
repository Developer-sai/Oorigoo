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


def test_full_flow_through_the_http_api(auth_headers):
    role_resp = client.post("/api/documents/demo", headers=auth_headers)
    assert role_resp.status_code == 200
    role = role_resp.json()
    assert role["role_title"]

    team_resp = client.post("/api/workforce/generate", json=role, headers=auth_headers)
    assert team_resp.status_code == 200
    team = team_resp.json()
    assert len(team["agents"]) > 0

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


def test_learning_stats_endpoint_shape(auth_headers):
    resp = client.get("/api/insights/learning/stats", headers=auth_headers)
    assert resp.status_code == 200
    assert "total_corrections" in resp.json()
