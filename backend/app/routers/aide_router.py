from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import get_current_user
from app.core.schemas import AIDEGenerateRequest, AIDEVenture
from app.services import aide_engine

router = APIRouter(prefix="/api/aide", tags=["aide"], dependencies=[Depends(get_current_user)])


@router.post("/generate", response_model=AIDEVenture)
async def generate_venture(req: AIDEGenerateRequest) -> AIDEVenture:
    return aide_engine.generate_aide_venture(req)


@router.get("/ventures", response_model=list[AIDEVenture])
async def list_ventures() -> list[AIDEVenture]:
    return aide_engine.list_ventures()


@router.get("/ventures/{venture_id}", response_model=AIDEVenture)
async def get_venture(venture_id: str) -> AIDEVenture:
    venture = aide_engine.get_venture(venture_id)
    if not venture:
        raise HTTPException(status_code=404, detail="AIDE venture not found")
    return venture
