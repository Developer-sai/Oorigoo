"""Organization / Team / Employee / User CRUD -- the client company's own
internal structure (distinct from AI WorkforceTeams), backed by the
relational SQLite tables in app.core.db.
"""
from __future__ import annotations

from app.core import db
from app.core.auth import hash_password
from app.core.schemas import CreateUserRequest, Employee, EmployeeStatus, Organization, Team, User


# ---- organizations ----

def create_organization(name: str, domain: str = "") -> Organization:
    org = Organization(name=name, domain=domain)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO organizations (id, name, domain, created_at) VALUES (?, ?, ?, ?)",
            (org.id, org.name, org.domain, org.created_at),
        )
    return org


def get_organization(org_id: str) -> Organization | None:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM organizations WHERE id = ?", (org_id,)).fetchone()
    return Organization(**dict(row)) if row else None


def list_organizations() -> list[Organization]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM organizations ORDER BY created_at").fetchall()
    return [Organization(**dict(r)) for r in rows]


# ---- teams ----

def create_team(org_id: str, name: str, department_code: str = "") -> Team:
    team = Team(org_id=org_id, name=name, department_code=department_code)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO teams (id, org_id, name, department_code, created_at) VALUES (?, ?, ?, ?, ?)",
            (team.id, team.org_id, team.name, team.department_code, team.created_at),
        )
    return team


def list_teams(org_id: str) -> list[Team]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM teams WHERE org_id = ? ORDER BY created_at", (org_id,)).fetchall()
    return [Team(**dict(r)) for r in rows]


def get_team(team_id: str) -> Team | None:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
    return Team(**dict(row)) if row else None


# ---- employees ----

def create_employee(
    org_id: str,
    full_name: str,
    team_id: str | None = None,
    email: str = "",
    role_title: str = "",
    status: EmployeeStatus = EmployeeStatus.ACTIVE,
) -> Employee:
    emp = Employee(
        org_id=org_id, team_id=team_id, full_name=full_name, email=email,
        role_title=role_title, status=status,
    )
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO employees (id, org_id, team_id, full_name, email, role_title, status, "
            "workforce_team_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (emp.id, emp.org_id, emp.team_id, emp.full_name, emp.email, emp.role_title,
             emp.status.value, emp.workforce_team_id, emp.created_at),
        )
    return emp


def list_employees(org_id: str, team_id: str | None = None, status: str | None = None) -> list[Employee]:
    query = "SELECT * FROM employees WHERE org_id = ?"
    params: list = [org_id]
    if team_id:
        query += " AND team_id = ?"
        params.append(team_id)
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY created_at"
    with db.connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [Employee(**dict(r)) for r in rows]


def get_employee(employee_id: str) -> Employee | None:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
    return Employee(**dict(row)) if row else None


def assign_workforce_to_employee(employee_id: str, workforce_team_id: str) -> Employee | None:
    with db.connect() as conn:
        conn.execute(
            "UPDATE employees SET workforce_team_id = ? WHERE id = ?", (workforce_team_id, employee_id)
        )
    return get_employee(employee_id)


# ---- users (auth accounts) ----

def create_user(org_id: str, body: CreateUserRequest) -> User:
    user = User(
        org_id=org_id, email=body.email.lower().strip(), full_name=body.full_name,
        role=body.role, team_id=body.team_id,
    )
    password_hash = hash_password(body.password)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO users (id, org_id, email, password_hash, full_name, role, team_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user.id, user.org_id, user.email, password_hash, user.full_name, user.role.value,
             user.team_id, user.created_at),
        )
    return user


def get_user_by_email(email: str) -> tuple[User, str, int] | None:
    """Returns (User, password_hash, token_version), or None if no account exists."""
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email.lower().strip(),)).fetchone()
    if not row:
        return None
    data = dict(row)
    password_hash = data.pop("password_hash")
    token_version = data.pop("token_version")
    return User(**data), password_hash, token_version


def get_token_version(user_id: str) -> int | None:
    """Cheap single-column check used on every authenticated request to see
    if a token issued before a password reset / role change / deactivation
    is still valid. Returns None if the user no longer exists."""
    with db.connect() as conn:
        row = conn.execute("SELECT token_version FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["token_version"] if row else None


def bump_token_version(user_id: str) -> None:
    """Invalidates every token issued for this user before now. Call this on
    password change, role change, or account deactivation."""
    with db.connect() as conn:
        conn.execute("UPDATE users SET token_version = token_version + 1 WHERE id = ?", (user_id,))


def list_users(org_id: str) -> list[User]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM users WHERE org_id = ? ORDER BY created_at", (org_id,)).fetchall()
    return [
        User(**{k: v for k, v in dict(r).items() if k not in ("password_hash", "token_version")})
        for r in rows
    ]
