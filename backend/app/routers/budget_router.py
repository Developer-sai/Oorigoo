from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.services import cost_ledger, team_budget

router = APIRouter(prefix="/api/budget", tags=["budget"], dependencies=[Depends(get_current_user)])


@router.get("/stats")
async def get_budget_stats() -> dict:
    """Global spend across every team/run: total $, total tokens, call
    volume, and a per-model breakdown -- all read directly from the cost
    ledger (app.services.cost_ledger), not a separate running total that
    could drift out of sync with it."""
    ledger = cost_ledger.recent_ledger(limit=5000)
    by_model: dict[str, float] = {}
    for row in ledger:
        by_model[row["model"]] = round(by_model.get(row["model"], 0.0) + row["cost_usd"], 6)
    return {
        "total_spend_usd": round(sum(row["cost_usd"] for row in ledger), 4),
        "total_tokens": sum(row["input_tokens"] + row["output_tokens"] for row in ledger),
        "total_calls": len(ledger),
        "spend_by_model": by_model,
    }


@router.get("/team/{team_id}")
async def get_team_budget(team_id: str) -> team_budget.TeamBudget:
    """A team's hard monthly spend cap and current usage -- same data as
    GET /api/workforce/{team_id}/budget, exposed here too under the
    dedicated budget-dashboard namespace the operator console reads from."""
    return team_budget.get_budget(team_id)
