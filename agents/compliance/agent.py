"""Compliance Agent -- implementation backing agents/compliance/SKILL.md.

Ported from workforce_generator.py's dict-driven construction.

This archetype is risk-gatable: for high-risk industries/roles a caller
may opt a generated workforce into `risk_gated_approval=True`, which makes
this agent's `requires_human_approval` true instead of the default
advisory-only behavior. The risk-scoring policy itself (which industries
count as high-risk, the score threshold) lives in workforce_generator.py
-- the single owner of that policy -- and is passed into build() here as
an already-computed bool, rather than re-derived in every archetype's own
agent.py. See app.services.agent_loader for how this file gets loaded,
and how workforce_generator.py falls back to its own built-in tables if
this file is missing or raises.
"""
from __future__ import annotations

from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

ARCHETYPE = AgentArchetype.COMPLIANCE

TRIGGERS: list[str] = [
    "complian", "polic", "regulat", "risk", "legal", "privacy", "governance",
    "gdpr", "sox", "contract", "audit", "clause", "litigation",
]

NAME = "Compliance Agent"
GOAL = "Check recommendations against policies, regulations, and risk constraints."
RATIONALE = (
    "Compliance review by a generalist human is error-prone under time pressure; this agent "
    "checks every output against the same policy/regulatory constraints, every time."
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
