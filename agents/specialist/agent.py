"""Specialist Agent -- implementation backing agents/specialist/SKILL.md.

Ported from workforce_generator.py's `_specialist_agent()`. The one agent
that's never generic: built directly from this JD's own top responsibility,
so a Sales, Engineering, or Support role gets an agent that's actually
about selling, coding, or supporting -- not a reused label. Like Human
Review, this archetype is never keyword-triggered (TRIGGERS is empty) --
app.services.workforce_generator._select_archetypes() adds it to every
generated workforce unconditionally, and it always runs first in the
pipeline. See app.services.agent_loader for how this file gets loaded,
and how workforce_generator.py falls back to its own built-in
construction if this file is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.SPECIALIST

TRIGGERS: list[str] = []


def build(role: BusinessRoleSchema, order: int, requires_human_approval: bool = False) -> AgentDefinition:
    primary = role.responsibilities[0] if role.responsibilities else (
        role.tasks[0].name if role.tasks else f"the core duties of a {role.role_title}"
    )
    return AgentDefinition(
        name=f"{role.role_title} Specialist Agent",
        archetype=ARCHETYPE,
        goal=f"Carry out the core, day-to-day work of the {role.role_title} role: {primary}.",
        instructions=(
            f"You perform the primary hands-on work of a {role.role_title} in the {role.industry} "
            f"industry, focused on: {primary}. Draw on the role's full responsibility list and "
            f"required skills ({', '.join(role.required_skills[:3]) or 'standard domain expertise'}) "
            f"to produce a concrete first-pass output for this task."
        ),
        order=order,
        requires_human_approval=False,
        rationale=(
            f"A human {role.role_title} context-switches between this and every other duty on their "
            f"plate; this agent produces a first-pass draft of '{primary}' the moment it's needed, "
            "with nothing else competing for its attention."
        ),
    )
