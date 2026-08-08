from fastapi.testclient import TestClient

from app.core.auth import hash_password, verify_password
from app.main import app

client = TestClient(app)


def test_hash_and_verify_password_round_trip():
    hashed = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("wrong password", hashed)


def test_hash_is_salted_differently_each_time():
    a = hash_password("same-password")
    b = hash_password("same-password")
    assert a != b  # different salts
    assert verify_password("same-password", a)
    assert verify_password("same-password", b)


def test_login_wrong_password_rejected(test_org):
    from app.core.schemas import CreateUserRequest, UserRole
    from app.services import company

    company.create_user(
        test_org.id,
        CreateUserRequest(email="loginfail@test.example", password="RightPass123!", full_name="Login Fail", role=UserRole.EMPLOYEE),
    )
    resp = client.post("/api/auth/login", json={"email": "loginfail@test.example", "password": "WrongPass"})
    assert resp.status_code == 401


def test_login_success_returns_token_and_user(test_admin_token, auth_headers):
    resp = client.post("/api/auth/login", json={"email": "admin@test.example", "password": "TestPass123!"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["access_token"]
    assert body["user"]["email"] == "admin@test.example"
    assert body["user"]["role"] == "admin"


def test_me_reflects_authenticated_user(auth_headers):
    resp = client.get("/api/auth/me", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["email"] == "admin@test.example"


def test_me_without_token_is_401():
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401


def test_non_admin_cannot_create_users(test_org):
    from app.core.auth import CurrentUser, create_access_token
    from app.core.schemas import CreateUserRequest, UserRole
    from app.services import company

    employee = company.create_user(
        test_org.id,
        CreateUserRequest(email="plain-employee@test.example", password="Pass123!", full_name="Plain Employee", role=UserRole.EMPLOYEE),
    )
    token = create_access_token(CurrentUser(
        id=employee.id, org_id=employee.org_id, email=employee.email,
        full_name=employee.full_name, role=employee.role.value, team_id=employee.team_id,
    ))
    resp = client.post(
        "/api/auth/users",
        json={"email": "new@test.example", "password": "Pass123!", "full_name": "New Person"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_admin_can_create_user_and_duplicate_email_rejected(auth_headers):
    resp = client.post(
        "/api/auth/users",
        json={"email": "created-by-admin@test.example", "password": "Pass123!", "full_name": "Created Person"},
        headers=auth_headers,
    )
    assert resp.status_code == 200

    dup = client.post(
        "/api/auth/users",
        json={"email": "created-by-admin@test.example", "password": "Pass123!", "full_name": "Dup"},
        headers=auth_headers,
    )
    assert dup.status_code == 409
