"""Conversational post-generation workforce editing -- the natural-language
counterpart to manually adding/removing agents in Workforce Studio.

Reuses app.services.consultation's deterministic directive parser (the same
"add compliance" / "exclude documentation" / "gate compliance" vocabulary a
human already uses in the pre-generation consultation chat) so the exact
same instructions work again *after* a team has been generated -- e.g.
"add a compliance agent" or "remove documentation, gate security" typed
against an existing, possibly-already-approved WorkforceTeam.

Deliberately reuses the same small, deterministic keyword parser rather
than adding a second, LLM-driven graph-editing path: what changed stays
inspectable and testable regardless of which model is configured, and it
means a team's pipeline can never be silently rewritten into a topology
generate_workforce() itself could never have produced.

Editing always resets the team back to PENDING_APPROVAL and clears any
prior approval -- a roster change must be re-reviewed before the team can
be run again, the same rule that already governs first-time generation
(see workforce_generator.approve_architecture).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.core.schemas import ArchitectureStatus, WorkforceTeam
from app.services import consultation, workforce_generator


@dataclass
class WorkforceEditResult:
    team: WorkforceTeam
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    risk_gate_changed: bool | None = None
    applied_directives: list[str] = field(default_factory=list)
    # False when the instruction contained no directive this parser
    # recognizes (e.g. a plain question) -- the team is returned unchanged.
    understood: bool = True


def edit_workforce(team: WorkforceTeam, instruction: str) -> WorkforceEditResult:
    """Apply one natural-language edit instruction to an existing team's
    agent roster. Never raises on unrecognized input -- an instruction with
    no directives this parser understands just returns understood=False
    with the team unchanged, the same "never break on free text" contract
    consultation._parse_directives already guarantees."""
    includes, excludes, risk_override, descriptions = consultation._parse_directives(instruction)
    current = {a.archetype for a in team.agents}

    to_add = [a for a in includes if a not in current]
    to_remove = [a for a in excludes if a in current and a not in consultation._MANDATORY_ARCHETYPES]

    if not to_add and not to_remove and risk_override is None:
        return WorkforceEditResult(team=team, understood=False)

    if to_remove:
        team.agents = [a for a in team.agents if a.archetype not in to_remove]

    # New agents inherit the risk-gate state already in effect on the
    # team's existing Compliance/Security agents, unless this same
    # instruction also carries an explicit risk-gate directive.
    risk_gated = risk_override if risk_override is not None else any(
        a.requires_human_approval for a in team.agents
        if a.archetype in workforce_generator._RISK_GATED_ARCHETYPES
    )
    for archetype in to_add:
        team.agents.append(
            workforce_generator.build_agent_for_archetype(archetype, team.source_role, risk_gated_approval=risk_gated)
        )

    if to_add or to_remove:
        team.agents = workforce_generator.reorder_agents(team.agents)

    if risk_override is not None:
        workforce_generator.set_risk_gated_approval(team, risk_override)

    team.architecture_status = ArchitectureStatus.PENDING_APPROVAL
    team.approved_by = None
    team.approved_at = None
    workforce_generator.persist_team(team)

    return WorkforceEditResult(
        team=team,
        added=[a.value for a in to_add],
        removed=[a.value for a in to_remove],
        risk_gate_changed=risk_override,
        applied_directives=descriptions,
    )
