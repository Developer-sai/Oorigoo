"""Security Agent -- implementation backing agents/security/SKILL.md.

Ported from workforce_generator.py's dict-driven construction.

Like Compliance, this archetype is risk-gatable: `requires_human_approval`
is computed by workforce_generator.py (the single owner of the risk-gating
policy -- high-risk industries, risk score threshold) and passed in here
already-decided, rather than re-derived per archetype. See
app.services.agent_loader for how this file gets loaded, and how
workforce_generator.py falls back to its own built-in tables if this file
is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.SECURITY

TRIGGERS: list[str] = [
    "security", "vulnerab", "penetrat", "encrypt", "access control",
    "authentication", "threat", "incident response", "gdpr", "pen test",
]

NAME = "Security Agent"
GOAL = "Review outputs and recommendations for security and access-control risk."
RATIONALE = (
    "A human reviewer may not have security expertise on hand for every output; this agent "
    "applies the same access-control/security checklist regardless of who's on shift."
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
