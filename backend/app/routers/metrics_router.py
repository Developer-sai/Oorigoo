from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.services import learning, metrics, model_router

router = APIRouter(prefix="/api/metrics", tags=["metrics"], dependencies=[Depends(get_current_user)])


@router.get("/roi")
async def get_roi() -> dict:
    """Enterprise ROI & verification dashboard data: workslop interception
    estimate, output-verification pass rate, governance decision
    breakdown, learning velocity, and token economics -- all aggregated
    from subsystems that already track this, not a separate metrics store."""
    return metrics.get_roi_metrics()


@router.get("/router")
async def get_router_stats() -> dict:
    """Model-routing telemetry: cheap vs. premium call volume, savings
    percent, average routing latency, and recent classification decisions."""
    return model_router.get_stats()


@router.get("/skills")
async def get_skills() -> dict:
    """Distilled skills: human corrections reduced to an explicit trigger
    rule + guideline (app.services.learning), with how often each has
    since been surfaced back into an agent's prompt."""
    records = learning.all_records()
    return {
        "total_distilled_skills": len(records),
        "skills": [
            {
                "id": r.id, "archetype": r.archetype, "industry": r.industry,
                "trigger_rule": r.trigger_rule, "guideline": r.guideline,
                "times_applied": r.times_applied, "created_at": r.created_at,
            }
            for r in records[:20]
        ],
    }
