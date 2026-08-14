from app.core.schemas import AgentArchetype, StepResult, StepStatus
from app.services import permissions
from app.services.permissions import Capability


def test_only_human_review_has_trigger_integration_capability():
    assert permissions.has_capability(AgentArchetype.HUMAN_REVIEW, Capability.TRIGGER_INTEGRATION)
    assert not permissions.has_capability(AgentArchetype.SPECIALIST, Capability.TRIGGER_INTEGRATION)
    assert not permissions.has_capability(AgentArchetype.COMPLIANCE, Capability.TRIGGER_INTEGRATION)


def test_all_archetypes_can_read_memory():
    for archetype in AgentArchetype:
        assert permissions.has_capability(archetype, Capability.READ_MEMORY)


def test_require_capability_raises_for_ungranted_capability():
    import pytest

    with pytest.raises(permissions.PermissionDenied):
        permissions.require_capability(AgentArchetype.SPECIALIST, Capability.TRIGGER_INTEGRATION)


def _step(archetype: AgentArchetype, status: StepStatus) -> StepResult:
    return StepResult(agent_id="a", agent_name="Agent", archetype=archetype, order=0, status=status)


def test_can_trigger_integrations_true_for_approved_human_review():
    step = _step(AgentArchetype.HUMAN_REVIEW, StepStatus.APPROVED)
    assert permissions.can_trigger_integrations(step) is True


def test_can_trigger_integrations_true_for_modified_human_review():
    step = _step(AgentArchetype.HUMAN_REVIEW, StepStatus.MODIFIED)
    assert permissions.can_trigger_integrations(step) is True


def test_can_trigger_integrations_false_for_rejected_human_review():
    step = _step(AgentArchetype.HUMAN_REVIEW, StepStatus.REJECTED)
    assert permissions.can_trigger_integrations(step) is False


def test_can_trigger_integrations_false_for_non_human_review_step():
    step = _step(AgentArchetype.SPECIALIST, StepStatus.COMPLETE)
    assert permissions.can_trigger_integrations(step) is False


def test_can_trigger_integrations_false_for_none():
    assert permissions.can_trigger_integrations(None) is False
