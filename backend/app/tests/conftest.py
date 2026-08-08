"""Points the test session at an isolated temp data directory, set BEFORE any
`app.*` module is imported (pytest always loads conftest.py first), so the
suite never reads or writes the real dev data under backend/data/ -- this
also isolates the SQLite file, since DB_PATH derives from OORIGOO_DATA_DIR.
"""
import os
import tempfile

os.environ["OORIGOO_DATA_DIR"] = tempfile.mkdtemp(prefix="oorigoo_test_data_")
os.environ["OORIGOO_LLM_PROVIDER"] = "heuristic"
os.environ["OORIGOO_JWT_SECRET"] = "test-secret-not-for-production"

import pytest  # noqa: E402

from app.core.auth import CurrentUser, create_access_token  # noqa: E402
from app.core.schemas import CreateUserRequest, UserRole  # noqa: E402
from app.services import company  # noqa: E402


@pytest.fixture(scope="session")
def test_org():
    return company.create_organization("Test Org", domain="test.example")


@pytest.fixture(scope="session")
def test_admin_token(test_org):
    user = company.create_user(
        test_org.id,
        CreateUserRequest(email="admin@test.example", password="TestPass123!", full_name="Test Admin", role=UserRole.ADMIN),
    )
    token_user = CurrentUser(
        id=user.id, org_id=user.org_id, email=user.email, full_name=user.full_name,
        role=user.role.value, team_id=user.team_id,
    )
    return create_access_token(token_user)


@pytest.fixture
def auth_headers(test_admin_token):
    return {"Authorization": f"Bearer {test_admin_token}"}
