"""Root Cause Agent -- implementation backing agents/root-cause/SKILL.md.

Ported from workforce_generator.py's dict-driven construction (Python-side
this archetype is `AgentArchetype.ROOT_CAUSE`; the agentskills.io `name`
field forbids underscores, hence the `root-cause` directory slug -- see
docs/AGENTS.md). See app.services.agent_loader for how this file gets
loaded, and how workforce_generator.py falls back to its own built-in
tables if this file is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.ROOT_CAUSE

TRIGGERS: list[str] = [
    "root cause", "complaint", "investigat", "diagnos", "incident",
    "troubleshoot", "debug", "postmortem", "escalation",
]

NAME = "Root Cause Agent"
GOAL = "Investigate underlying causes behind issues or complaints."
RATIONALE = (
    "Root-cause investigation by hand is slow and often stops at the first plausible answer; "
    "this agent systematically works through the documented failure modes for this role."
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
