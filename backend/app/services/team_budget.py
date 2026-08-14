"""Budget governor: a hard per-team monthly spend cap. Wraps app.services.
cost_ledger (reuses its pricing/cost calculation -- no second pricing
table to keep in sync) with a running per-team total and a pause flag.
Once a team crosses its configured cap, workflow_engine refuses to run
further non-human-review steps for that team's runs until an admin raises
the cap, instead of a bug or a runaway loop draining unlimited spend
overnight.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.core import db as _db
from app.core.utils import now_iso as _now

_CONFIG_TABLE = "team_budgets"
_DEFAULT_MONTHLY_BUDGET_USD = 100.0


class TeamBudget(BaseModel):
    team_id: str
    monthly_budget_usd: float = _DEFAULT_MONTHLY_BUDGET_USD
    current_spend_usd: float = 0.0
    is_paused: bool = False
    updated_at: str = Field(default_factory=_now)


class BudgetExceededError(RuntimeError):
    def __init__(self, team_id: str, current_spend_usd: float, monthly_budget_usd: float) -> None:
        self.team_id = team_id
        self.current_spend_usd = current_spend_usd
        self.monthly_budget_usd = monthly_budget_usd
        super().__init__(
            f"team '{team_id}' budget exceeded: ${current_spend_usd:.2f} of ${monthly_budget_usd:.2f}"
        )


_teams: dict[str, TeamBudget] = {}


def _load() -> None:
    for raw in _db.doc_all(_CONFIG_TABLE):
        try:
            budget = TeamBudget.model_validate(raw)
            _teams[budget.team_id] = budget
        except Exception:
            continue


_load()


def _persist(budget: TeamBudget) -> None:
    _db.doc_upsert(_CONFIG_TABLE, budget.team_id, budget.model_dump(), created_at=budget.updated_at)


def get_budget(team_id: str) -> TeamBudget:
    return _teams.setdefault(team_id, TeamBudget(team_id=team_id))


def set_monthly_budget(team_id: str, amount_usd: float) -> TeamBudget:
    budget = get_budget(team_id)
    budget.monthly_budget_usd = amount_usd
    budget.updated_at = _now()
    if budget.current_spend_usd < amount_usd:
        budget.is_paused = False  # raising the cap above current spend un-pauses the team
    _persist(budget)
    return budget


def is_exceeded(team_id: str) -> bool:
    budget = _teams.get(team_id)
    return bool(budget and (budget.is_paused or budget.current_spend_usd >= budget.monthly_budget_usd))


def record(team_id: str, cost_usd: float) -> TeamBudget:
    budget = get_budget(team_id)
    budget.current_spend_usd = round(budget.current_spend_usd + cost_usd, 6)
    budget.updated_at = _now()
    if budget.current_spend_usd >= budget.monthly_budget_usd:
        budget.is_paused = True
    _persist(budget)
    return budget
