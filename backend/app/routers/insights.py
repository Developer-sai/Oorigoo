from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.services import knowledge_graph, learning

router = APIRouter(prefix="/api/insights", tags=["insights"], dependencies=[Depends(get_current_user)])


@router.get("/knowledge-graph")
async def get_knowledge_graph() -> dict:
    return knowledge_graph.build_graph()


@router.get("/departments")
async def get_departments() -> list[dict]:
    return knowledge_graph.department_summary()


@router.get("/learning", response_model=list[learning.LearningRecord])
async def get_learning_records() -> list[learning.LearningRecord]:
    return learning.all_records()


@router.get("/learning/stats")
async def get_learning_stats() -> dict:
    return learning.stats()
