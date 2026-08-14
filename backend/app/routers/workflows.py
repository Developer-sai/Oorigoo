from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.core.auth import get_current_user, verify_token
from app.core.schemas import IntegrationResult, WorkflowRun
from app.services import agent_evals, integrations, team_budget, tracing, workflow_engine, workforce_generator
from app.services.ws_manager import manager

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


class StartRunRequest(BaseModel):
    team_id: str


@router.post("/start", response_model=WorkflowRun, dependencies=[Depends(get_current_user)])
async def start_workflow(body: StartRunRequest) -> WorkflowRun:
    team = workforce_generator.get_team(body.team_id)
    if not team:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    seed_context = team.source_role.raw_text_excerpt
    try:
        return await workflow_engine.start_run(team, seed_context=seed_context)
    except workflow_engine.ArchitectureNotApprovedError:
        raise HTTPException(
            status_code=409,
            detail="This workforce's architecture hasn't been approved yet -- "
            "review and approve it (POST /api/workforce/{team_id}/approve) before starting a run.",
        )
    except team_budget.BudgetExceededError as exc:
        raise HTTPException(
            status_code=402,
            detail=f"Team budget exceeded: ${exc.current_spend_usd:.2f} of ${exc.monthly_budget_usd:.2f}. "
            "Raise the cap (POST /api/workforce/{team_id}/budget) to resume.",
        )


@router.get("", response_model=list[WorkflowRun], dependencies=[Depends(get_current_user)])
async def list_workflows() -> list[WorkflowRun]:
    return workflow_engine.list_runs()


@router.get("/{run_id}", response_model=WorkflowRun, dependencies=[Depends(get_current_user)])
async def get_workflow(run_id: str) -> WorkflowRun:
    run = workflow_engine.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    return run


@router.get("/{run_id}/executions", response_model=list[IntegrationResult], dependencies=[Depends(get_current_user)])
async def get_executions(run_id: str) -> list[IntegrationResult]:
    return integrations.results_for_run(run_id)


@router.get("/{run_id}/trace", dependencies=[Depends(get_current_user)])
async def get_run_trace(run_id: str) -> list[dict]:
    """The full structured span history for a run -- "what happened at
    step 14 of 30" is answerable here instead of grepping logs."""
    return tracing.get_trace(run_id)


@router.get("/{run_id}/eval", dependencies=[Depends(get_current_user)])
async def get_run_eval(run_id: str) -> dict:
    """Trajectory-level eval: scores the whole run (governance compliance,
    per-step completeness/output-quality/grounding), not a single call."""
    run = workflow_engine.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    team = workforce_generator.get_team(run.team_id)
    report = agent_evals.evaluate_run(run, source_role=team.source_role if team else None)
    return {
        "run_id": report.run_id, "score": report.score, "passed": report.passed,
        "findings": report.findings, "per_step": report.per_step,
    }


@router.websocket("/ws/{run_id}")
async def workflow_ws(websocket: WebSocket, run_id: str, token: str = "", since_seq: int = -1) -> None:
    # Browsers can't set custom headers on a WebSocket handshake, so the JWT
    # travels as a query parameter instead of an Authorization header. Same
    # token, same validation (including the token_version revocation check)
    # as every REST call. Closing before accept() means the handshake never
    # upgrades -- ASGI servers (uvicorn) reject it as a plain HTTP 403, so an
    # unauthenticated client never joins the broadcast.
    if not token or verify_token(token) is None:
        await websocket.close(code=4001)
        return
    # since_seq: a client reconnecting after a drop passes the last `seq` it
    # saw so it gets everything it missed replayed before live events
    # resume, instead of silently skipping straight to whatever happens next.
    await manager.connect(run_id, websocket, since_seq=since_seq if since_seq >= 0 else None)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(run_id, websocket)
