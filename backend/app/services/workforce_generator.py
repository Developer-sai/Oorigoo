"""AI Workforce Generator.

Transforms a BusinessRoleSchema (extracted from a job description / SOP)
into a specialized multi-agent team, ordered into an execution pipeline
that always ends with a Human Review Agent (Human Governance Layer).

── Architecture review lifecycle ────────────────────────────────────────────
generate_workforce() produces a *proposal*, not a live workforce: a role
research brief (why this role is worth automating, generated once via the
configured LLM provider), a per-agent rationale (why each archetype earns
its place in the pipeline), and architecture_status=PENDING_APPROVAL. A
team in that state cannot be run (see workflows.py's start_workflow) --
only approve_architecture() (called once a human has reviewed the roster,
possibly after editing agents via the workforce router) unlocks it.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from app.core import config
from app.core import db as _db
from app.core.schemas import (
    AgentArchetype,
    AgentDefinition,
    ArchitectureStatus,
    BusinessRoleSchema,
    WorkforceTeam,
)
from app.core.utils import now_iso as _now
from app.services import agent_loader, llm_provider, web_search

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

# Why each archetype earns its place in the pipeline -- what it does
# faster or more consistently than a human doing this role manually.
# Shown to the user during architecture review, alongside the role
# research brief, before they approve the design (see generate_workforce).
_AGENT_RATIONALES = {
    AgentArchetype.ANALYST: (
        "A human re-deriving trends from raw data by hand is slow and inconsistent between "
        "reviewers; this agent applies the same KPI analysis method every time, instantly."
    ),
    AgentArchetype.RESEARCH: (
        "Manually tracking market/regulatory context means someone has to remember to check -- "
        "this agent surfaces relevant background on every single run, not just when someone thinks of it."
    ),
    AgentArchetype.QUALITY: (
        "Human QA reviewers fatigue and miss things on the 50th check of the day; this agent "
        "applies the same business-rule checklist with no drop-off in attention."
    ),
    AgentArchetype.COMPLIANCE: (
        "Compliance review by a generalist human is error-prone under time pressure; this agent "
        "checks every output against the same policy/regulatory constraints, every time."
    ),
    AgentArchetype.ROOT_CAUSE: (
        "Root-cause investigation by hand is slow and often stops at the first plausible answer; "
        "this agent systematically works through the documented failure modes for this role."
    ),
    AgentArchetype.OPERATIONS: (
        "Manually routing and sequencing work across a pipeline introduces delay at every handoff; "
        "this agent coordinates execution with no wait time between steps."
    ),
    AgentArchetype.REPORTING: (
        "Turning raw findings into a clear report is repetitive, mechanical work for a human; "
        "this agent synthesizes the same information into a consistent format instantly."
    ),
    AgentArchetype.DOCUMENTATION: (
        "Documentation is the first thing humans skip under deadline pressure; this agent produces "
        "it as a standard part of every run instead of an optional afterthought."
    ),
    AgentArchetype.SECURITY: (
        "A human reviewer may not have security expertise on hand for every output; this agent "
        "applies the same access-control/security checklist regardless of who's on shift."
    ),
    AgentArchetype.HUMAN_REVIEW: (
        "The one step that must never be delegated: a human makes the final call before anything "
        "generated by the pipeline is published or acted on."
    ),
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


def _select_archetypes(
    role: BusinessRoleSchema,
    forced_include: list[AgentArchetype] | None = None,
    forced_exclude: list[AgentArchetype] | None = None,
) -> list[AgentArchetype]:
    corpus = " ".join(
        role.responsibilities + [t.name for t in role.tasks] + role.kpis + role.business_rules + role.risks
    ).lower()

    # Prefer each archetype's own agents/<name>/agent.py TRIGGERS if that
    # file is present and loaded successfully; fall back to the built-in
    # dict otherwise (missing agents/ dir, e.g. a minimal deploy, or a
    # broken agent.py -- either way, selection must never break).
    selected = {
        archetype
        for archetype, fallback_keywords in _ARCHETYPE_TRIGGERS.items()
        if any(k in corpus for k in (agent_loader.get_triggers(archetype) or fallback_keywords))
    }

    # Every workforce gets a role-specific Specialist, an Analyst, and Reporting
    # so the team is never thin or generic, plus the mandatory Human Review.
    selected.add(AgentArchetype.SPECIALIST)
    selected.add(AgentArchetype.ANALYST)
    selected.add(AgentArchetype.REPORTING)
    selected.add(AgentArchetype.HUMAN_REVIEW)

    # A pre-decision consultation (app.services.consultation) can force an
    # archetype in/out of the roster explicitly -- e.g. "add compliance"
    # for a role whose JD text happened not to trip the compliance
    # keywords. Specialist and Human Review are never excludable: one is
    # this workforce's only role-specific agent, the other is the one
    # governance checkpoint that's never optional.
    _MANDATORY = {AgentArchetype.SPECIALIST, AgentArchetype.HUMAN_REVIEW}
    for archetype in forced_include or []:
        selected.add(archetype)
    for archetype in forced_exclude or []:
        if archetype not in _MANDATORY:
            selected.discard(archetype)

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
        rationale=(
            f"A human {role.role_title} context-switches between this and every other duty on their "
            f"plate; this agent produces a first-pass draft of '{primary}' the moment it's needed, "
            "with nothing else competing for its attention."
        ),
    )


# --------------------------------------------------------------------------
# Human-in-the-loop design: which decisions never get delegated. By default
# only the terminal Human Review step gates the pipeline (the existing,
# always-on behavior). For regulated/high-risk roles a caller can opt into
# *additional* checkpoints -- generate_workforce(role, risk_gated_approval=True)
# -- so Compliance/Security don't just advise silently but require a human
# to actually let the pipeline proceed past them. Opt-in, not a silent
# default change: a workforce someone already relies on doesn't suddenly
# demand more approval clicks without them asking for it.
# --------------------------------------------------------------------------

_HIGH_RISK_INDUSTRIES = {"Healthcare", "Banking", "Insurance"}
_RISK_GATED_ARCHETYPES = (AgentArchetype.COMPLIANCE, AgentArchetype.SECURITY)
_RISK_THRESHOLD_FOR_GATING = 0.5


def risk_score(role: BusinessRoleSchema) -> float:
    """0.0-1.0: a simple, explicit, inspectable risk model -- regulated
    industries and the volume of documented risks/business rules raise
    the score. Not a substitute for real compliance judgment, but a real,
    testable policy input instead of an implicit assumption."""
    score = 0.0
    if role.industry in _HIGH_RISK_INDUSTRIES:
        score += 0.5
    score += min(0.3, len(role.risks) * 0.05)
    score += min(0.2, len(role.business_rules) * 0.02)
    return min(1.0, score)


def _build_agent(
    archetype: AgentArchetype, role: BusinessRoleSchema, order: int, risk_gated_approval: bool = False
) -> AgentDefinition:
    # The risk-gating *policy* (which archetypes are gatable, at what risk
    # threshold) stays owned here, not in agents/<name>/agent.py -- each
    # agent.py just receives the final bool, so this is the one place that
    # decides it, whether construction happens via agent_loader or the
    # built-in fallback below.
    requires_approval = archetype == AgentArchetype.HUMAN_REVIEW or (
        risk_gated_approval and archetype in _RISK_GATED_ARCHETYPES and risk_score(role) >= _RISK_THRESHOLD_FOR_GATING
    )

    # Prefer this archetype's own agents/<name>/agent.py implementation if
    # present and loaded successfully; fall back to the built-in
    # dict-driven construction otherwise (missing agents/ dir or a broken
    # agent.py must never break workforce generation).
    from_file = agent_loader.build_agent(archetype, role, order, requires_human_approval=requires_approval)
    if from_file is not None:
        return from_file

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
        requires_human_approval=requires_approval,
        rationale=_AGENT_RATIONALES[archetype],
    )


def preview_archetypes(
    role: BusinessRoleSchema,
    forced_include: list[AgentArchetype] | None = None,
    forced_exclude: list[AgentArchetype] | None = None,
) -> list[AgentArchetype]:
    """Public entry point to _select_archetypes() -- lets a caller (e.g.
    app.services.consultation, negotiating a roster before a team is ever
    generated) preview what generate_workforce() would select for a given
    role + preference set, without actually creating a WorkforceTeam."""
    return _select_archetypes(role, forced_include=forced_include, forced_exclude=forced_exclude)


def build_agent_for_archetype(
    archetype: AgentArchetype, role: BusinessRoleSchema, order: int = 0, risk_gated_approval: bool = False
) -> AgentDefinition:
    """Public entry point to _build_agent() for callers that need a single
    representative agent for an archetype without generating a whole team
    -- e.g. app.services.state_graph_engine's archetype-level state graph
    viewer, which has no real WorkforceTeam to draw from."""
    return _build_agent(archetype, role, order, risk_gated_approval=risk_gated_approval)


def reorder_agents(agents: list[AgentDefinition]) -> list[AgentDefinition]:
    """Public entry point for app.services.workflow_editor: after adding or
    removing agents from an already-generated team's roster, put the
    remaining set back into the same canonical _PIPELINE_ORDER used at
    first generation and reassign contiguous `order` values."""
    ordered = sorted(agents, key=lambda a: _PIPELINE_ORDER.index(a.archetype))
    for i, agent in enumerate(ordered):
        agent.order = i
    return ordered


def set_risk_gated_approval(team: WorkforceTeam, risk_gated_approval: bool) -> None:
    """Public entry point for app.services.workflow_editor: apply a risk-gate
    on/off directive to an already-generated team's Compliance/Security
    agents, using the exact same policy generate_workforce() applies at
    first generation (_RISK_GATED_ARCHETYPES, _RISK_THRESHOLD_FOR_GATING)."""
    gate = risk_gated_approval and risk_score(team.source_role) >= _RISK_THRESHOLD_FOR_GATING
    for agent in team.agents:
        if agent.archetype in _RISK_GATED_ARCHETYPES:
            agent.requires_human_approval = gate


def _estimate_savings(role: BusinessRoleSchema) -> tuple[float, float]:
    hours_per_week = sum(t.est_hours_per_week for t in role.tasks) or len(role.responsibilities) * 2.0
    # Assume automation reclaims 70% of the manual time currently spent on these tasks.
    hours_saved = round(hours_per_week * 0.7, 1)
    cost_saved = round(hours_saved * 4.33 * config.DEFAULT_HOURLY_COST_USD, 2)
    return hours_saved, cost_saved


def _generate_role_research(role: BusinessRoleSchema) -> str:
    """Background research brief on the role itself: what it typically
    involves day-to-day, common failure modes when done manually, and
    where the proposed agent roster beats a human on speed/consistency.

    Generated via the configured LLM provider chain (the zero-dependency
    heuristic provider by default -- still produces a real, if simple,
    grounded summary from the role's own extracted data). By default this
    makes no outbound web request at all; if the operator has configured
    OpenRouter with an API key, it's optionally enriched with a real
    general web search (app.services.web_search) -- gracefully skipped,
    never a hard failure, if that isn't configured or the search fails.
    """
    prompt = (
        f"Research brief: automating the {role.role_title} role in the {role.industry} industry. "
        "Cover (1) what this role does day-to-day, (2) common failure modes when it's done manually, "
        "(3) where a well-designed agent pipeline is faster or more consistent than a human doing it alone."
    )
    context = "\n".join(
        role.responsibilities + [t.name for t in role.tasks] + role.kpis + role.business_rules + role.required_skills
    )
    brief = llm_provider.get_provider_chain().complete(prompt, context)

    web_context = web_search.search(
        f"Common tools, typical KPIs, and current best practices for a {role.role_title} role "
        f"in the {role.industry} industry"
    )
    if web_context:
        brief += (
            "\n\n---\nWeb search context (general web search via OpenRouter, not a targeted-source "
            f"lookup):\n{web_context}"
        )

    return brief


def generate_workforce(
    role: BusinessRoleSchema,
    risk_gated_approval: bool = False,
    forced_include: list[AgentArchetype] | None = None,
    forced_exclude: list[AgentArchetype] | None = None,
) -> WorkforceTeam:
    archetypes = _select_archetypes(role, forced_include=forced_include, forced_exclude=forced_exclude)
    agents = [_build_agent(a, role, i, risk_gated_approval=risk_gated_approval) for i, a in enumerate(archetypes)]
    hours_saved, cost_saved = _estimate_savings(role)

    team = WorkforceTeam(
        name=f"{role.role_title} Intelligence Workforce",
        source_role=role,
        agents=agents,
        estimated_hours_saved_per_week=hours_saved,
        estimated_cost_saved_per_month_usd=cost_saved,
        role_research_summary=_generate_role_research(role),
        architecture_status=ArchitectureStatus.PENDING_APPROVAL,
    )
    _teams[team.id] = team
    persist_team(team)
    return team


def approve_architecture(team_id: str, approved_by: str) -> WorkforceTeam | None:
    """The architecture review gate: moves a proposed workforce from
    PENDING_APPROVAL to APPROVED. Only an APPROVED team can be run (see
    workflows.py's start_workflow) -- generating a workforce never makes
    it runnable by itself."""
    team = _teams.get(team_id)
    if team is None:
        return None
    team.architecture_status = ArchitectureStatus.APPROVED
    team.approved_by = approved_by
    team.approved_at = _now()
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


def register_team(team: WorkforceTeam) -> WorkforceTeam:
    """Public entry point for a caller that built a WorkforceTeam itself
    (e.g. app.services.dsl_compiler.to_workforce_team, linearizing a
    WorkflowGraphDSL) rather than through generate_workforce() -- registers
    it into the same in-memory + persisted registry every other team lives
    in, so it's listable/gettable/approvable through the normal lifecycle."""
    _teams[team.id] = team
    persist_team(team)
    return team


_load_teams()


def get_team(team_id: str) -> WorkforceTeam | None:
    return _teams.get(team_id)


def list_teams() -> list[WorkforceTeam]:
    return sorted(_teams.values(), key=lambda t: t.created_at, reverse=True)
