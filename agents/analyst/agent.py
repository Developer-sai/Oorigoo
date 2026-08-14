"""Analyst Agent -- implementation backing agents/analyst/SKILL.md.

Ported from workforce_generator.py's dict-driven construction so this
archetype's name/goal/instructions/rationale/trigger-keywords live as
actual code in this folder, not just as entries in shared dicts. See
app.services.agent_loader for how this file gets loaded, and how
workforce_generator.py falls back to its own built-in tables if this
file is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.ANALYST

TRIGGERS: list[str] = [
    "analy", "trend", "data", "kpi", "metric", "forecast", "revenue",
    "conversion", "performance", "budget", "financial", "spend", "expense",
    "headcount", "pipeline coverage",
]

NAME = "Analytics Agent"
GOAL = "Analyze operational data and detect trends relevant to the role's KPIs."
RATIONALE = (
    "A human re-deriving trends from raw data by hand is slow and inconsistent between "
    "reviewers; this agent applies the same KPI analysis method every time, instantly."
)


def build(role: BusinessRoleSchema, order: int, requires_human_approval: bool = False) -> AgentDefinition:
    default_focus = "the role's core responsibilities"
    focus = ", ".join(role.responsibilities[:3]) or default_focus
    rules = ", ".join(role.business_rules[:3]) or "standard company policy"
    instructions = (
        f"You support the {role.role_title} function in the {role.industry} industry. "
        f"Focus on: {focus}. "
        f"Respect these business rules: {rules}."
    )
    return AgentDefinition(
        name=NAME,
        archetype=ARCHETYPE,
        goal=GOAL,
        instructions=instructions,
        order=order,
        requires_human_approval=requires_human_approval,
        rationale=RATIONALE,
    )
