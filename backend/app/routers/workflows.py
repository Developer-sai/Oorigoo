from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.core.auth import get_current_user, verify_token
from app.core.schemas import IntegrationResult, WorkflowRun
from app.services import integrations, workflow_engine, workforce_generator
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
    return await workflow_engine.start_run(team, seed_context=seed_context)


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


@router.websocket("/ws/{run_id}")
async def workflow_ws(websocket: WebSocket, run_id: str, token: str = "") -> None:
    # Browsers can't set custom headers on a WebSocket handshake, so the JWT
    # travels as a query parameter instead of an Authorization header. Same
    # token, same validation (including the token_version revocation check)
    # as every REST call. Closing before accept() means the handshake never
    # upgrades -- ASGI servers (uvicorn) reject it as a plain HTTP 403, so an
    # unauthenticated client never joins the broadcast.
    if not token or verify_token(token) is None:
        await websocket.close(code=4001)
        return
    await manager.connect(run_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(run_id, websocket)
