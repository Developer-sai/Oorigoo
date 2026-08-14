"""Operations Agent -- implementation backing agents/operations/SKILL.md.

Ported from workforce_generator.py's dict-driven construction. See
app.services.agent_loader for how this file gets loaded, and how
workforce_generator.py falls back to its own built-in tables if this
file is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.OPERATIONS

TRIGGERS: list[str] = [
    "workflow", "coordinat", "execut", "process", "schedul", "onboard",
    "deploy", "logistics", "ticket", "provisioning", "procurement", "payroll",
]

NAME = "Operations Agent"
GOAL = "Coordinate task execution and route work across the pipeline."
RATIONALE = (
    "Manually routing and sequencing work across a pipeline introduces delay at every handoff; "
    "this agent coordinates execution with no wait time between steps."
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
