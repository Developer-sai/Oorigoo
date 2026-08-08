from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_create_and_list_team(auth_headers):
    resp = client.post("/api/company/teams", json={"name": "Test Engineering", "department_code": "ENG"}, headers=auth_headers)
    assert resp.status_code == 200
    team = resp.json()
    assert team["name"] == "Test Engineering"

    list_resp = client.get("/api/company/teams", headers=auth_headers)
    assert any(t["id"] == team["id"] for t in list_resp.json())


def test_create_and_list_employees_scoped_to_team(auth_headers):
    team = client.post("/api/company/teams", json={"name": "Test Sales", "department_code": "SAL"}, headers=auth_headers).json()

    emp_resp = client.post(
        "/api/company/employees",
        json={"full_name": "Jamie Rivera", "team_id": team["id"], "role_title": "Account Executive"},
        headers=auth_headers,
    )
    assert emp_resp.status_code == 200
    employee = emp_resp.json()
    assert employee["team_id"] == team["id"]

    filtered = client.get(f"/api/company/employees?team_id={team['id']}", headers=auth_headers).json()
    assert any(e["id"] == employee["id"] for e in filtered)


def test_get_employee_404_for_unknown_id(auth_headers):
    resp = client.get("/api/company/employees/does-not-exist", headers=auth_headers)
    assert resp.status_code == 404


def test_onboard_employee_generates_and_links_workforce(auth_headers):
    emp_resp = client.post(
        "/api/company/employees",
        json={"full_name": "Onboarding Test", "role_title": "Support Specialist", "status": "new_hire"},
        headers=auth_headers,
    )
    employee = emp_resp.json()
    assert employee["workforce_team_id"] is None

    onboard_resp = client.post(
        f"/api/company/employees/{employee['id']}/onboard",
        json={"role_description": "# Support Specialist\n## Responsibilities\n- Resolve customer tickets\n- Escalate unresolved issues\n"},
        headers=auth_headers,
    )
    assert onboard_resp.status_code == 200
    team = onboard_resp.json()
    assert len(team["agents"]) > 0

    updated = client.get(f"/api/company/employees/{employee['id']}", headers=auth_headers).json()
    assert updated["workforce_team_id"] == team["id"]


def test_get_my_organization(auth_headers, test_org):
    resp = client.get("/api/company/organization", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == test_org.id
