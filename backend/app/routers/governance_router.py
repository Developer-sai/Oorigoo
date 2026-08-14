from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth import CurrentUser, get_current_user
from app.core.schemas import AuditLogEntry, GovernanceDecision, GovernanceRequest, WorkflowRun
from app.services import governance, learning, team_budget, workflow_engine, workforce_generator

logger = logging.getLogger("oorigoo.governance")

router = APIRouter(prefix="/api/governance", tags=["governance"], dependencies=[Depends(get_current_user)])


class DecisionRequest(BaseModel):
    decision: GovernanceDecision
    notes: str = Field(default="", max_length=1000)
    modified_output: str | None = Field(default=None, max_length=5000)


class DecisionResponse(BaseModel):
    request: GovernanceRequest
    run: WorkflowRun


@router.get("/queue", response_model=list[GovernanceRequest])
async def queue() -> list[GovernanceRequest]:
    return governance.list_pending()


@router.get("", response_model=list[GovernanceRequest])
async def all_requests() -> list[GovernanceRequest]:
    return governance.list_all()


@router.get("/audit", response_model=list[AuditLogEntry])
async def audit_all() -> list[AuditLogEntry]:
    return governance.all_audit_log()


@router.get("/audit/{run_id}", response_model=list[AuditLogEntry])
async def audit_for_run(run_id: str) -> list[AuditLogEntry]:
    return governance.audit_log_for(run_id)


@router.get("/audit-search", response_model=list[AuditLogEntry])
async def audit_search(q: str) -> list[AuditLogEntry]:
    return governance.search_audit_log(q)


@router.get("/audit-verify")
async def audit_verify() -> dict:
    """Walks the hash-chained audit log and reports whether it's internally
    consistent, and if not, the id of the first entry where it breaks."""
    return governance.verify_audit_chain()


@router.post("/{request_id}/decide", response_model=DecisionResponse)
async def decide(
    request_id: str, body: DecisionRequest, user: CurrentUser = Depends(get_current_user)
) -> DecisionResponse:
    req = governance.get_request(request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Governance request not found")
    if body.decision == GovernanceDecision.MODIFY and not body.modified_output:
        raise HTTPException(status_code=400, detail="modified_output is required for a modify decision")
    if not workflow_engine.is_resumable(req.run_id):
        logger.warning(
            "Rejected decide() on run_id=%s: not resumable (likely orphaned by a server restart)",
            req.run_id,
        )
        raise HTTPException(status_code=409, detail="This run cannot be resumed. Please start a new workflow.")

    # Reviewer identity comes from the authenticated session, not client input --
    # trusting a client-supplied name would let anyone spoof who approved what.
    updated_req = governance.decide(
        request_id, body.decision, user.full_name, body.notes, body.modified_output
    )

    if body.decision == GovernanceDecision.MODIFY and req.producer_archetype and body.modified_output:
        run = workflow_engine.get_run(req.run_id)
        team = workforce_generator.get_team(run.team_id) if run else None
        if team:
            learning.record_correction(
                archetype=req.producer_archetype,
                role_title=team.source_role.role_title,
                industry=team.source_role.industry,
                original=req.recommendation,
                corrected=body.modified_output,
            )

    try:
        run = await workflow_engine.resume_after_decision(req.run_id, body.decision, body.modified_output)
    except team_budget.BudgetExceededError as exc:
        raise HTTPException(
            status_code=402,
            detail=f"Team budget exceeded: ${exc.current_spend_usd:.2f} of ${exc.monthly_budget_usd:.2f}. "
            "Raise the cap (POST /api/workforce/{team_id}/budget) to resume.",
        )
    return DecisionResponse(request=updated_req, run=run)
