"""Deterministic workforce readiness scoring -- a 0-100 score across four
pillars (Role Fit, Security, Operational, Economics), computed purely
from a WorkforceTeam's own already-generated, structured fields. No LLM
call: the same team always produces the same score, and every point is
traceable to a real field on the team (which is the point -- a model's
own opinion of its work isn't a substitute for an inspectable, repeatable
check).

Adapted from the "Agent 12 readiness scorer" idea in the SolsArch
reference architecture, redefined around what Oorigoo actually has:
role coverage from BusinessRoleSchema, risk gating from
workforce_generator.risk_score(), pipeline shape from AgentDefinition.order,
and savings estimates already computed by generate_workforce().
"""
from __future__ import annotations

import itertools
import re

from app.core.schemas import AgentArchetype, ReadinessPillarScore, WorkforceReadinessScore, WorkforceTeam
from app.services import workforce_generator

_WORD_RE = re.compile(r"[a-z0-9]{4,}")
_HIGH_RISK_THRESHOLD = 0.5


def _agent_text(team: WorkforceTeam) -> str:
    return " ".join(f"{a.goal} {a.instructions}" for a in team.agents).lower()


def _role_fit_score(team: WorkforceTeam) -> ReadinessPillarScore:
    role = team.source_role
    archetypes = {a.archetype for a in team.agents}
    notes: list[str] = []

    has_specialist = AgentArchetype.SPECIALIST in archetypes
    score = 10.0 if has_specialist else 0.0
    notes.append("role-specific Specialist agent present" if has_specialist else "no Specialist agent -- roster is generic, not role-specific")

    responsibilities = role.responsibilities or []
    if responsibilities:
        agent_text = _agent_text(team)
        covered = sum(
            1 for r in responsibilities
            if any(w in agent_text for w in _WORD_RE.findall(r.lower()))
        )
        ratio = covered / len(responsibilities)
        score += round(15.0 * ratio, 1)
        notes.append(f"{covered}/{len(responsibilities)} documented responsibilities referenced by at least one agent")
    else:
        notes.append("role has no documented responsibilities to check coverage against")

    return ReadinessPillarScore(label="Role Fit", score=min(25.0, score), max_score=25.0, notes=notes)


def _security_score(team: WorkforceTeam) -> ReadinessPillarScore:
    role = team.source_role
    risk = workforce_generator.risk_score(role)
    archetypes = {a.archetype for a in team.agents}
    has_compliance = AgentArchetype.COMPLIANCE in archetypes
    has_security = AgentArchetype.SECURITY in archetypes
    gated = any(
        a.archetype in (AgentArchetype.COMPLIANCE, AgentArchetype.SECURITY) and a.requires_human_approval
        for a in team.agents
    )
    notes = [f"computed risk score: {risk:.2f} (0-1)"]

    if risk >= _HIGH_RISK_THRESHOLD:
        gates_present = int(has_compliance) + int(has_security)
        score = {2: 25.0, 1: 15.0, 0: 5.0}[gates_present]
        if gates_present < 2:
            missing = "Compliance and Security" if gates_present == 0 else ("Compliance" if not has_compliance else "Security")
            notes.append(f"high-risk role is missing a {missing} agent")
        notes.append(
            "risk-gated human approval is active on Compliance/Security" if gated
            else "consider enabling risk-gated human approval for this high-risk role"
        )
    else:
        score = 22.0 + (3.0 if (has_compliance or has_security) else 0.0)
        notes.append("role is not high-risk by the current risk model")

    return ReadinessPillarScore(label="Security & Compliance", score=min(25.0, score), max_score=25.0, notes=notes)


def _operational_score(team: WorkforceTeam) -> ReadinessPillarScore:
    ordered = sorted(team.agents, key=lambda a: a.order)
    notes: list[str] = []
    score = 0.0

    if ordered:
        score += 5.0
        notes.append(f"{len(ordered)} agent(s) in the pipeline")
    else:
        notes.append("empty pipeline -- nothing to run")

    strictly_increasing = all(a.order < b.order for a, b in itertools.pairwise(ordered))
    score += 10.0 if strictly_increasing else 0.0
    notes.append("execution order is well-formed" if strictly_increasing else "execution order has gaps or duplicates")

    ends_with_human_review = bool(ordered) and ordered[-1].archetype == AgentArchetype.HUMAN_REVIEW
    score += 10.0 if ends_with_human_review else 0.0
    notes.append(
        "pipeline ends with Human Review" if ends_with_human_review
        else "pipeline does NOT end with Human Review -- nothing gates final publication"
    )

    return ReadinessPillarScore(label="Operational Feasibility", score=min(25.0, score), max_score=25.0, notes=notes)


def _economics_score(team: WorkforceTeam) -> ReadinessPillarScore:
    notes: list[str] = []
    score = 0.0
    if team.estimated_hours_saved_per_week > 0:
        score += 12.0
        notes.append(f"{team.estimated_hours_saved_per_week}h/week estimated savings")
    else:
        notes.append("no estimated hours saved -- role had no responsibilities/tasks to size against")
    if team.estimated_cost_saved_per_month_usd > 0:
        score += 13.0
        notes.append(f"${team.estimated_cost_saved_per_month_usd:,.2f}/month estimated cost savings")
    else:
        notes.append("no estimated cost savings")
    return ReadinessPillarScore(label="Economics", score=min(25.0, score), max_score=25.0, notes=notes)


def score_workforce(team: WorkforceTeam) -> WorkforceReadinessScore:
    role_fit = _role_fit_score(team)
    security = _security_score(team)
    operational = _operational_score(team)
    economics = _economics_score(team)
    total = round(role_fit.score + security.score + operational.score + economics.score, 1)

    # "Critical" security gap: a high-risk role visibly missing a required
    # gate (score < 15, see _security_score's 2/1/0-gate table) blocks
    # deployment-readiness even if the other three pillars are strong --
    # a good diagram/ROI story never offsets a real, known compliance gap.
    deployment_ready = total >= 60 and security.score >= 15

    return WorkforceReadinessScore(
        team_id=team.id, role_fit=role_fit, security=security, operational=operational,
        economics=economics, total=total, deployment_ready=deployment_ready,
    )
