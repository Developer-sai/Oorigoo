from app.core.schemas import AgentArchetype
from app.services.agent_harness import AgentHarness, build_harness


def test_build_harness_grants_tools_scoped_to_archetype():
    harness = build_harness("agent-1", AgentArchetype.COMPLIANCE, "collection-x")
    assert harness.can_use_tool("search_memory")
    assert harness.can_use_tool("impact_analysis")


def test_human_review_harness_has_no_tools():
    harness = build_harness("agent-2", AgentArchetype.HUMAN_REVIEW, "collection-x")
    assert not harness.can_use_tool("search_memory")
    assert not harness.can_use_tool("impact_analysis")


def test_harness_denies_tool_not_in_its_allowlist():
    harness = build_harness("agent-3", AgentArchetype.REPORTING, "collection-x")
    assert not harness.can_use_tool("impact_analysis")  # not granted to REPORTING


def test_clamp_context_respects_max_chars():
    harness = AgentHarness(
        agent_id="agent-4", archetype=AgentArchetype.SPECIALIST, memory_collection="collection-x",
        max_context_chars=10,
    )
    assert harness.clamp_context("this text is much longer than ten characters") == "this text "


def test_clamp_output_respects_max_chars():
    harness = AgentHarness(
        agent_id="agent-5", archetype=AgentArchetype.SPECIALIST, memory_collection="collection-x",
        max_output_chars=5,
    )
    assert harness.clamp_output("way too long") == "way t"
