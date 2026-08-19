import os
import subprocess
import sys
from pathlib import Path

from app.core.schemas import CreateUserRequest, UserRole
from app.services import company

_BACKEND_DIR = Path(__file__).resolve().parents[2]


def _cli_env(data_dir: Path) -> dict:
    env = dict(os.environ)
    env["OORIGOO_DATA_DIR"] = str(data_dir)
    env["OORIGOO_LLM_PROVIDER"] = "heuristic"
    env["OORIGOO_JWT_SECRET"] = "test-secret-for-cli-check"
    return env


def test_create_admin_creates_a_real_org_and_admin_user_no_fake_data():
    org = company.create_organization("Real Test Org", domain="realtest.example")
    user = company.create_user(
        org.id, CreateUserRequest(email="admin@realtest.example", password="RealPass123", full_name="Real Admin", role=UserRole.ADMIN),
    )
    assert user.role == UserRole.ADMIN
    assert user.org_id == org.id
    # No fake teams/employees created alongside it -- unlike the old seed_demo.py.
    assert company.list_teams(org.id) == []
    assert company.list_employees(org.id) == []


def test_create_admin_cli_rejects_a_weak_password(tmp_path):
    """Runs the real CLI entry point as a subprocess (exactly how an
    operator would invoke it) with a password that fails the app's own
    complexity rule -- must exit non-zero with a clear message, not create
    a broken/partial account."""
    result = subprocess.run(
        [
            sys.executable, "-m", "app.create_admin",
            "--org", "Weak Password Co", "--email", "admin@weak.example",
            "--password", "weak", "--name", "Admin",
        ],
        capture_output=True, text=True, timeout=30, env=_cli_env(tmp_path), cwd=str(_BACKEND_DIR), check=False,
    )
    assert result.returncode != 0
    assert "Invalid admin account details" in result.stderr


def test_create_admin_cli_creates_a_working_account(tmp_path):
    """Runs the real CLI end-to-end (subprocess) against an isolated data
    dir -- the real proof this replaces seed_demo.py's bootstrap capability
    without any fake org/employee data alongside it."""
    result = subprocess.run(
        [
            sys.executable, "-m", "app.create_admin",
            "--org", "CLI Test Org", "--domain", "clitest.example",
            "--email", "admin@clitest.example", "--password", "RealPass123", "--name", "CLI Admin",
        ],
        capture_output=True, text=True, timeout=30, env=_cli_env(tmp_path), cwd=str(_BACKEND_DIR), check=False,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r} stderr={result.stderr!r}"
    assert "Created organization 'CLI Test Org'" in result.stdout
    assert "admin@clitest.example" in result.stdout
