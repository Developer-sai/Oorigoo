"""Quality Agent -- implementation backing agents/quality/SKILL.md.

Ported from workforce_generator.py's dict-driven construction. See
app.services.agent_loader for how this file gets loaded, and how
workforce_generator.py falls back to its own built-in tables if this
file is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.QUALITY

TRIGGERS: list[str] = [
    "quality", "error", "validat", "defect", "test case", "bug", "regression",
    "qa", "accuracy", "code review", "peer review",
]

NAME = "Quality Agent"
GOAL = "Validate outputs against business rules and flag errors or inconsistencies."
RATIONALE = (
    "Human QA reviewers fatigue and miss things on the 50th check of the day; this agent "
    "applies the same business-rule checklist with no drop-off in attention."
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
