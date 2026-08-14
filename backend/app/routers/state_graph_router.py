"""State Graph Studio API: agent-level and workforce-level execution state
graphs (see app.services.state_graph_engine), standalone LangGraph Python
export, and dry-run step-by-step simulation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.core.auth import get_current_user
from app.core.schemas import AgentArchetype
from app.services import state_graph_engine, workforce_generator

router = APIRouter(prefix="/api/state-graphs", tags=["state-graphs"], dependencies=[Depends(get_current_user)])


def _get_team_or_404(team_id: str):
    team = workforce_generator.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Workforce team not found")
    return team


def _get_agent_or_404(team, agent_id: str):
    agent = next((a for a in team.agents if a.id == agent_id), None)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found in this workforce team")
    return agent


def _parse_archetype_or_404(archetype: str) -> AgentArchetype:
    try:
        return AgentArchetype(archetype)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Unknown archetype '{archetype}'")


@router.get("/workforces/{team_id}")
async def get_workforce_state_graph(team_id: str) -> dict:
    team = _get_team_or_404(team_id)
    return state_graph_engine.build_workforce_state_graph(team)


@router.get("/workforces/{team_id}/agents/{agent_id}")
async def get_agent_state_graph(team_id: str, agent_id: str) -> dict:
    team = _get_team_or_404(team_id)
    agent = _get_agent_or_404(team, agent_id)
    return state_graph_engine.build_agent_state_graph(agent, team.source_role, team.id)


@router.get("/archetypes/{archetype}")
async def get_archetype_state_graph(archetype: str) -> dict:
    parsed = _parse_archetype_or_404(archetype)
    return state_graph_engine.build_archetype_state_graph(parsed)


@router.get("/workforces/{team_id}/agents/{agent_id}/code")
async def export_agent_code(team_id: str, agent_id: str) -> Response:
    team = _get_team_or_404(team_id)
    agent = _get_agent_or_404(team, agent_id)
    code = state_graph_engine.generate_agent_langgraph_code(agent, team.source_role, team.id)
    filename = f"{agent.archetype.value}_agent_workflow.py"
    return Response(
        content=code, media_type="text/x-python",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/archetypes/{archetype}/code")
async def export_archetype_code(archetype: str) -> Response:
    parsed = _parse_archetype_or_404(archetype)
    agent = workforce_generator.build_agent_for_archetype(parsed, state_graph_engine._DEMO_ROLE, order=0)
    code = state_graph_engine.generate_agent_langgraph_code(agent)
    filename = f"{parsed.value}_agent_workflow.py"
    return Response(
        content=code, media_type="text/x-python",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class SimulateRequest(BaseModel):
    entity_type: str  # "agent" | "archetype"
    entity_id: str
    input_payload: dict | None = None


@router.post("/simulate")
async def simulate(body: SimulateRequest) -> dict:
    try:
        return state_graph_engine.simulate_state_graph(body.entity_type, body.entity_id, body.input_payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
