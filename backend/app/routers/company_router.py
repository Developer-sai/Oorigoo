"""Organization / Team / Employee management -- the client company's own
internal structure. Scoped to the caller's own organization; every route
requires auth, mutating routes require manager or admin.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.auth import CurrentUser, get_current_user, require_manager_or_admin
from app.core.schemas import Employee, EmployeeStatus, Organization, Team, WorkforceTeam
from app.services import bi_engine, company, workforce_generator

router = APIRouter(prefix="/api/company", tags=["company"], dependencies=[Depends(get_current_user)])


class CreateTeamRequest(BaseModel):
    name: str
    department_code: str = ""


class CreateEmployeeRequest(BaseModel):
    full_name: str
    team_id: str | None = None
    email: str = ""
    role_title: str = ""
    status: EmployeeStatus = EmployeeStatus.ACTIVE


class OnboardEmployeeRequest(BaseModel):
    role_description: str


@router.get("/organization", response_model=Organization)
async def get_my_organization(user: CurrentUser = Depends(get_current_user)) -> Organization:
    org = company.get_organization(user.org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org


@router.get("/teams", response_model=list[Team])
async def list_teams(user: CurrentUser = Depends(get_current_user)) -> list[Team]:
    return company.list_teams(user.org_id)


@router.post("/teams", response_model=Team)
async def create_team(body: CreateTeamRequest, user: CurrentUser = Depends(require_manager_or_admin)) -> Team:
    return company.create_team(user.org_id, body.name, body.department_code)


@router.get("/employees", response_model=list[Employee])
async def list_employees(
    team_id: str | None = None, status: str | None = None, user: CurrentUser = Depends(get_current_user)
) -> list[Employee]:
    return company.list_employees(user.org_id, team_id=team_id, status=status)


@router.post("/employees", response_model=Employee)
async def create_employee(
    body: CreateEmployeeRequest, user: CurrentUser = Depends(require_manager_or_admin)
) -> Employee:
    return company.create_employee(
        user.org_id, body.full_name, team_id=body.team_id, email=body.email,
        role_title=body.role_title, status=body.status,
    )


@router.get("/employees/{employee_id}", response_model=Employee)
async def get_employee(employee_id: str, user: CurrentUser = Depends(get_current_user)) -> Employee:
    emp = company.get_employee(employee_id)
    if not emp or emp.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Employee not found")
    return emp


@router.post("/employees/{employee_id}/onboard", response_model=WorkforceTeam)
async def onboard_employee(
    employee_id: str, body: OnboardEmployeeRequest, user: CurrentUser = Depends(require_manager_or_admin)
) -> WorkforceTeam:
    """Generate an AI workforce tailored to this employee's role and link it to
    them -- the onboarding agent suite for a new hire, or a role change for an
    existing employee."""
    emp = company.get_employee(employee_id)
    if not emp or emp.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Employee not found")

    role = bi_engine.analyze_document(f"{emp.full_name} - {emp.role_title or 'role'}", body.role_description)
    team = workforce_generator.generate_workforce(role)
    company.assign_workforce_to_employee(employee_id, team.id)
    return team
