from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import get_current_user
from app.core.schemas import BusinessRoleSchema, IntegrationConfig, WorkforceTeam
from app.services import workforce_generator

router = APIRouter(prefix="/api/workforce", tags=["workforce"], dependencies=[Depends(get_current_user)])


@router.post("/generate", response_model=WorkforceTeam)
async def generate_workforce(role: BusinessRoleSchema) -> WorkforceTeam:
    return workforce_generator.generate_workforce(role)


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
