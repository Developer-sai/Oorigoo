from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.core.auth import CurrentUser, get_current_user
from app.core.schemas import BusinessRoleSchema, IntegrationConfig, WorkforceReadinessScore, WorkforceTeam
from app.services import (
    consultation,
    iac_generator,
    langgraph_code_generator,
    readiness_scorer,
    team_budget,
    workflow_editor,
    workflow_zip_exporter,
    workforce_generator,
)

router = APIRouter(prefix="/api/workforce", tags=["workforce"], dependencies=[Depends(get_current_user)])


@router.post("/generate", response_model=WorkforceTeam)
async def generate_workforce(
    role: BusinessRoleSchema, risk_gated_approval: bool = False, consultation_session_id: str | None = None,
) -> WorkforceTeam:
    """`consultation_session_id` is optional: if the human held a
    pre-decision consultation (see app.services.consultation) about this
    role's roster before generating, its resolved preferences (forced
    archetype include/exclude, risk gating) are applied here. Omitting it
    generates exactly as before -- the consultation step is opt-in, not a
    required detour."""
    forced_include = forced_exclude = None
    if consultation_session_id:
        session = consultation.get_session(consultation_session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Consultation session not found")
        forced_include = session.preferences.forced_include
        forced_exclude = session.preferences.forced_exclude
        risk_gated_approval = risk_gated_approval or session.preferences.risk_gated_approval

    return workforce_generator.generate_workforce(
        role, risk_gated_approval=risk_gated_approval, forced_include=forced_include, forced_exclude=forced_exclude,
    )


@router.get("", response_model=list[WorkforceTeam])
async def list_workforces() -> list[WorkforceTeam]:
    return workforce_generator.list_teams()


@router.get("/{team_id}", response_model=WorkforceTeam)
async def get_workforce(team_id: str) -> WorkforceTeam:
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    return team


@router.post("/{team_id}/integrations", response_model=WorkforceTeam)
async def add_integration(team_id: str, integration: IntegrationConfig) -> WorkforceTeam:
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    team.integrations.append(integration)
    workforce_generator.persist_team(team)
    return team


@router.delete("/{team_id}/integrations/{integration_id}", response_model=WorkforceTeam)
async def remove_integration(team_id: str, integration_id: str) -> WorkforceTeam:
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    team.integrations = [i for i in team.integrations if i.id != integration_id]
    workforce_generator.persist_team(team)
    return team


@router.post("/{team_id}/approve", response_model=WorkforceTeam)
async def approve_architecture(team_id: str, user: CurrentUser = Depends(get_current_user)) -> WorkforceTeam:
    """The architecture review gate: a freshly generated workforce starts
    PENDING_APPROVAL and cannot be run (see /api/workflows/start) until a
    human explicitly approves the proposed agent roster here."""
    team = workforce_generator.approve_architecture(team_id, approved_by=user.full_name)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    return team


class EditWorkforceRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class WorkforceEditResponse(BaseModel):
    team: WorkforceTeam
    added: list[str]
    removed: list[str]
    risk_gate_changed: bool | None
    applied_directives: list[str]
    understood: bool


@router.post("/{team_id}/edit", response_model=WorkforceEditResponse)
async def edit_workforce(team_id: str, body: EditWorkforceRequest) -> WorkforceEditResponse:
    """Conversational roster edit against an *already-generated* team --
    "add compliance", "remove documentation", "gate security" -- the same
    directive vocabulary app.services.consultation understands pre-generation,
    now reusable after the fact. Always resets the team to PENDING_APPROVAL
    so the change gets re-reviewed before the team can run again."""
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")

    result = workflow_editor.edit_workforce(team, body.instruction)
    return WorkforceEditResponse(
        team=result.team, added=result.added, removed=result.removed,
        risk_gate_changed=result.risk_gate_changed, applied_directives=result.applied_directives,
        understood=result.understood,
    )


@router.get("/{team_id}/langgraph-code")
async def get_langgraph_code(team_id: str) -> Response:
    """Standalone, runnable LangGraph Python source for this team's
    approved pipeline -- real langgraph.graph.StateGraph code, not a
    description of it. Requires architecture_status=APPROVED, the same
    gate that unlocks starting a live run."""
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    if team.architecture_status.value != "approved":
        raise HTTPException(status_code=409, detail="Approve the workforce architecture before exporting its code")

    code = langgraph_code_generator.generate_code(team, filename=f"{team.id}_workflow.py")
    return Response(
        content=code, media_type="text/x-python",
        headers={"Content-Disposition": f'attachment; filename="{team.id}_workflow.py"'},
    )


@router.get("/{team_id}/export-zip")
async def export_workflow_zip(team_id: str) -> Response:
    """A self-contained, runnable ZIP: the standalone LangGraph code for
    this team's approved pipeline plus a small local test server + UI to
    actually run it. Requires architecture_status=APPROVED, the same gate
    /langgraph-code already enforces -- exporting standalone code implies
    the roster has been reviewed."""
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    if team.architecture_status.value != "approved":
        raise HTTPException(status_code=409, detail="Approve the workforce architecture before exporting its code")

    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    return Response(
        content=zip_bytes, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{team.id}_workflow_bundle.zip"'},
    )


@router.get("/{team_id}/budget")
async def get_budget(team_id: str) -> team_budget.TeamBudget:
    return team_budget.get_budget(team_id)


class SetBudgetRequest(BaseModel):
    # ge=0, not gt=0: setting the cap to exactly $0 is a legitimate way for
    # an admin to immediately freeze a team's spend, not an invalid input.
    monthly_budget_usd: float = Field(ge=0)


@router.post("/{team_id}/budget")
async def set_budget(team_id: str, body: SetBudgetRequest) -> team_budget.TeamBudget:
    """Hard per-team monthly spend cap: once current_spend_usd reaches
    this, workflow_engine refuses to run further non-human-review steps
    for this team's runs until an admin raises the cap here."""
    return team_budget.set_monthly_budget(team_id, body.monthly_budget_usd)


@router.get("/{team_id}/readiness", response_model=WorkforceReadinessScore)
async def get_readiness(team_id: str) -> WorkforceReadinessScore:
    """Deterministic 0-100 deployment-readiness score (Role Fit, Security,
    Operational, Economics) -- computed from this team's own fields, no
    LLM call, reproducible on every request."""
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    return readiness_scorer.score_workforce(team)


@router.get("/{team_id}/iac")
async def get_iac(team_id: str) -> dict:
    """Structured IaC (storage + security group + IAM role) for this
    team's minimal execution environment, plus the symbolic security
    checker's findings and a valid resource-creation order."""
    team = workforce_generator.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")

    resources, was_unchanged = iac_generator.generate_iac_idempotent(team)
    order = iac_generator.resolve_creation_order(resources)
    return {
        "resources": [asdict(r) for r in resources],
        "security_findings": iac_generator.check_security(resources),
        "creation_order": order,
        "unchanged_since_last_generation": was_unchanged,
    }
