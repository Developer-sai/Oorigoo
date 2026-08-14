"""Guardrails & permissions: an explicit capability model for what an
agent step is allowed to *do* (as opposed to app.services.agent_harness,
which scopes what it can *read*/which tools it can call). The one
capability that actually matters in Oorigoo's pipeline is triggering a
side effect that leaves the platform (a webhook/email send via
app.services.integrations) -- this makes the rule an explicit, checkable
function instead of an implicit "well, integrations only get called from
one place in the code" assumption.
"""
from __future__ import annotations

from enum import Enum

from app.core.schemas import AgentArchetype, StepResult, StepStatus


class Capability(str, Enum):
    READ_MEMORY = "read_memory"
    EXECUTE_TOOL = "execute_tool"
    TRIGGER_INTEGRATION = "trigger_integration"


_ARCHETYPE_CAPABILITIES: dict[AgentArchetype, frozenset[Capability]] = {
    archetype: frozenset({Capability.READ_MEMORY, Capability.EXECUTE_TOOL})
    for archetype in AgentArchetype
}
# Only the Human Review step -- and only once a human has actually approved
# or approved-with-modification it -- can authorize work leaving the
# platform. No AI-generated step gets this capability at all: a governance
# decision is a hard requirement, not a preference an agent could bypass.
_ARCHETYPE_CAPABILITIES[AgentArchetype.HUMAN_REVIEW] = frozenset(
    {Capability.READ_MEMORY, Capability.TRIGGER_INTEGRATION}
)

_APPROVED_STATUSES = (StepStatus.APPROVED, StepStatus.MODIFIED)


class PermissionDenied(RuntimeError):
    pass


def has_capability(archetype: AgentArchetype, capability: Capability) -> bool:
    return capability in _ARCHETYPE_CAPABILITIES.get(archetype, frozenset())


def require_capability(archetype: AgentArchetype, capability: Capability) -> None:
    if not has_capability(archetype, capability):
        raise PermissionDenied(f"archetype '{archetype.value}' does not have capability '{capability.value}'")


def can_trigger_integrations(final_step: StepResult | None) -> bool:
    """The actual guardrail: integrations may only fire once the run's
    final step was a Human Review that was approved or approved-with-
    modification -- never on a rejected step, and never on any step whose
    archetype lacks TRIGGER_INTEGRATION in the first place."""
    if final_step is None:
        return False
    if not has_capability(final_step.archetype, Capability.TRIGGER_INTEGRATION):
        return False
    return final_step.status in _APPROVED_STATUSES
