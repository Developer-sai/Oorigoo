"""AI Workforce Generator.

Transforms a BusinessRoleSchema (extracted from a job description / SOP)
into a specialized multi-agent team, ordered into an execution pipeline
that always ends with a Human Review Agent (Human Governance Layer).
"""
from __future__ import annotations

from app.core import config
from app.core import db as _db
from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema, WorkforceTeam

# Keyword triggers -> archetype. A role pulls in every archetype whose
# keywords appear in its extracted text, so the generated team reflects
# what that specific role actually does. Deliberately broad across
# departments -- engineering, sales, HR, marketing, finance, legal, support,
# product, DevOps -- so any uploaded JD produces a well-populated, relevant
# pipeline, not just regulated-industry QA roles.
_ARCHETYPE_TRIGGERS: dict[AgentArchetype, list[str]] = {
    AgentArchetype.ANALYST: [
        "analy", "trend", "data", "kpi", "metric", "forecast", "revenue",
        "conversion", "performance", "budget", "financial", "spend", "expense",
        "headcount", "pipeline coverage",
    ],
    AgentArchetype.RESEARCH: [
        "research", "market", "benchmark", "industry", "competitor", "prospect",
        "lead gen", "sourcing", "landscape", "candidate sourcing", "talent pool",
    ],
    AgentArchetype.QUALITY: [
        "quality", "error", "validat", "defect", "test case", "bug", "regression",
        "qa", "accuracy", "code review", "peer review",
    ],
    AgentArchetype.COMPLIANCE: [
        "complian", "polic", "regulat", "risk", "legal", "privacy", "governance",
        "gdpr", "sox", "contract", "audit", "clause", "litigation",
    ],
    AgentArchetype.ROOT_CAUSE: [
        "root cause", "complaint", "investigat", "diagnos", "incident",
        "troubleshoot", "debug", "postmortem", "escalation",
    ],
    AgentArchetype.OPERATIONS: [
        "workflow", "coordinat", "execut", "process", "schedul", "onboard",
        "deploy", "logistics", "ticket", "provisioning", "procurement", "payroll",
    ],
    AgentArchetype.REPORTING: [
        "report", "presentat", "summary", "dashboard", "stakeholder", "update",
    ],
    AgentArchetype.DOCUMENTATION: [
        "document", "documentation", "spec", "api doc", "architecture",
        "readme", "knowledge base", "wiki", "playbook", "sop", "handbook",
        "training material",
    ],
    AgentArchetype.SECURITY: [
        "security", "vulnerab", "penetrat", "encrypt", "access control",
        "authentication", "threat", "incident response", "gdpr", "pen test",
    ],
}

_AGENT_NAMES = {
    AgentArchetype.ANALYST: "Analytics Agent",
    AgentArchetype.RESEARCH: "Research Agent",
    AgentArchetype.QUALITY: "Quality Agent",
    AgentArchetype.COMPLIANCE: "Compliance Agent",
    AgentArchetype.ROOT_CAUSE: "Root Cause Agent",
    AgentArchetype.OPERATIONS: "Operations Agent",
    AgentArchetype.REPORTING: "Reporting Agent",
    AgentArchetype.DOCUMENTATION: "Documentation Agent",
    AgentArchetype.SECURITY: "Security Agent",
    AgentArchetype.HUMAN_REVIEW: "Human Review Agent",
}

_AGENT_GOALS = {
    AgentArchetype.ANALYST: "Analyze operational data and detect trends relevant to the role's KPIs.",
    AgentArchetype.RESEARCH: "Gather external information, market context, and regulatory updates.",
    AgentArchetype.QUALITY: "Validate outputs against business rules and flag errors or inconsistencies.",
    AgentArchetype.COMPLIANCE: "Check recommendations against policies, regulations, and risk constraints.",
    AgentArchetype.ROOT_CAUSE: "Investigate underlying causes behind issues or complaints.",
    AgentArchetype.OPERATIONS: "Coordinate task execution and route work across the pipeline.",
    AgentArchetype.REPORTING: "Synthesize findings into a clear business report.",
    AgentArchetype.DOCUMENTATION: "Produce and maintain clear documentation for the work performed.",
    AgentArchetype.SECURITY: "Review outputs and recommendations for security and access-control risk.",
    AgentArchetype.HUMAN_REVIEW: "Present the pipeline's recommendation to a human for approval before publication.",
}

# Fixed pipeline order; Human Review always runs last. SPECIALIST -- the
# agent built directly from this specific role's own top responsibility --
# runs first, so every workforce leads with something unique to that JD
# rather than a generic template.
_PIPELINE_ORDER = [
    AgentArchetype.SPECIALIST,
    AgentArchetype.RESEARCH,
    AgentArchetype.ANALYST,
    AgentArchetype.ROOT_CAUSE,
    AgentArchetype.QUALITY,
    AgentArchetype.SECURITY,
    AgentArchetype.COMPLIANCE,
    AgentArchetype.DOCUMENTATION,
    AgentArchetype.OPERATIONS,
    AgentArchetype.REPORTING,
    AgentArchetype.HUMAN_REVIEW,
]


def _select_archetypes(role: BusinessRoleSchema) -> list[AgentArchetype]:
    corpus = " ".join(
        role.responsibilities + [t.name for t in role.tasks] + role.kpis + role.business_rules + role.risks
    ).lower()

    selected = {
        archetype
        for archetype, keywords in _ARCHETYPE_TRIGGERS.items()
        if any(k in corpus for k in keywords)
    }

    # Every workforce gets a role-specific Specialist, an Analyst, and Reporting
    # so the team is never thin or generic, plus the mandatory Human Review.
    selected.add(AgentArchetype.SPECIALIST)
    selected.add(AgentArchetype.ANALYST)
    selected.add(AgentArchetype.REPORTING)
    selected.add(AgentArchetype.HUMAN_REVIEW)

    return [a for a in _PIPELINE_ORDER if a in selected]


def _specialist_agent(role: BusinessRoleSchema, order: int) -> AgentDefinition:
    """The one agent that's never generic: built directly from this JD's own
    top responsibility, so a Sales, Engineering, or Support role gets an agent
    that's actually about selling, coding, or supporting -- not a reused label."""
    primary = role.responsibilities[0] if role.responsibilities else (
        role.tasks[0].name if role.tasks else f"the core duties of a {role.role_title}"
    )
    return AgentDefinition(
        name=f"{role.role_title} Specialist Agent",
        archetype=AgentArchetype.SPECIALIST,
        goal=f"Carry out the core, day-to-day work of the {role.role_title} role: {primary}.",
        instructions=(
            f"You perform the primary hands-on work of a {role.role_title} in the {role.industry} "
            f"industry, focused on: {primary}. Draw on the role's full responsibility list and "
            f"required skills ({', '.join(role.required_skills[:3]) or 'standard domain expertise'}) "
            f"to produce a concrete first-pass output for this task."
        ),
        order=order,
        requires_human_approval=False,
    )


def _build_agent(archetype: AgentArchetype, role: BusinessRoleSchema, order: int) -> AgentDefinition:
    if archetype == AgentArchetype.SPECIALIST:
        return _specialist_agent(role, order)

    default_focus = "the role's core responsibilities"
    focus = ", ".join(role.responsibilities[:3]) or default_focus
    rules = ", ".join(role.business_rules[:3]) or "standard company policy"
    instructions = (
        f"You support the {role.role_title} function in the {role.industry} industry. "
        f"Focus on: {focus}. "
        f"Respect these business rules: {rules}."
    )
    return AgentDefinition(
        name=_AGENT_NAMES[archetype],
        archetype=archetype,
        goal=_AGENT_GOALS[archetype],
        instructions=instructions,
        order=order,
        requires_human_approval=archetype == AgentArchetype.HUMAN_REVIEW,
    )


def _estimate_savings(role: BusinessRoleSchema) -> tuple[float, float]:
    hours_per_week = sum(t.est_hours_per_week for t in role.tasks) or len(role.responsibilities) * 2.0
    # Assume automation reclaims 70% of the manual time currently spent on these tasks.
    hours_saved = round(hours_per_week * 0.7, 1)
    cost_saved = round(hours_saved * 4.33 * config.DEFAULT_HOURLY_COST_USD, 2)
    return hours_saved, cost_saved


def generate_workforce(role: BusinessRoleSchema) -> WorkforceTeam:
    archetypes = _select_archetypes(role)
    agents = [_build_agent(a, role, i) for i, a in enumerate(archetypes)]
    hours_saved, cost_saved = _estimate_savings(role)

    team = WorkforceTeam(
        name=f"{role.role_title} Intelligence Workforce",
        source_role=role,
        agents=agents,
        estimated_hours_saved_per_week=hours_saved,
        estimated_cost_saved_per_month_usd=cost_saved,
    )
    _teams[team.id] = team
    persist_team(team)
    return team


# --------------------------------------------------------------------------
# Workforce registry, persisted to SQLite so it survives a restart
# --------------------------------------------------------------------------

_DOC_TABLE = "workforce_teams"
_teams: dict[str, WorkforceTeam] = {}


def _load_teams() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            team = WorkforceTeam.model_validate(raw)
            _teams[team.id] = team
        except Exception:
            continue


def persist_team(team: WorkforceTeam) -> None:
    _db.doc_upsert(_DOC_TABLE, team.id, team.model_dump(), created_at=team.created_at)


_load_teams()


def get_team(team_id: str) -> WorkforceTeam | None:
    return _teams.get(team_id)


def list_teams() -> list[WorkforceTeam]:
    return sorted(_teams.values(), key=lambda t: t.created_at, reverse=True)
