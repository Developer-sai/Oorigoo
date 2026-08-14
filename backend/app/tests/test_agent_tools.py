import time

from app.core.schemas import AgentArchetype
from app.services import agent_tools
from app.services.agent_harness import AgentHarness, build_harness
from app.services.agent_tools import Tool, ToolRegistry


def test_call_denies_tool_outside_harness_permission():
    harness = build_harness("agent-1", AgentArchetype.HUMAN_REVIEW, "collection-x")
    result = agent_tools.registry.call("search_memory", {"collection": "x", "query": "y"}, harness)
    assert result.ok is False
    assert "not permitted" in result.error


def test_call_unknown_tool_fails_cleanly():
    # Permitted by the harness but never registered -- isolates the "tool
    # doesn't exist" path from the "not permitted" path checked above.
    harness = AgentHarness(agent_id="agent-2", archetype=AgentArchetype.RESEARCH, memory_collection="x", allowed_tools=("no_such_tool",))
    registry = ToolRegistry()
    result = registry.call("no_such_tool", {}, harness)
    assert result.ok is False
    assert "no such tool" in result.error


def test_call_validates_required_parameters():
    harness = build_harness("agent-3", AgentArchetype.ANALYST, "collection-x")
    result = agent_tools.registry.call("lookup_kpi", {"kpis": ["a", "b"]}, harness)  # missing "keyword"
    assert result.ok is False
    assert "missing required parameter" in result.error


def test_call_validates_parameter_types():
    harness = build_harness("agent-4", AgentArchetype.ANALYST, "collection-x")
    result = agent_tools.registry.call("lookup_kpi", {"kpis": "not-a-list", "keyword": "x"}, harness)
    assert result.ok is False
    assert "expected list" in result.error


def test_lookup_kpi_filters_by_keyword():
    harness = build_harness("agent-5", AgentArchetype.ANALYST, "collection-x")
    result = agent_tools.registry.call(
        "lookup_kpi", {"kpis": ["Win rate", "NPS score", "Win margin"], "keyword": "win"}, harness
    )
    assert result.ok is True
    assert result.output == ["Win rate", "Win margin"]


def test_tool_call_never_crashes_on_handler_exception():
    def _boom(**kwargs):
        raise RuntimeError("handler exploded")

    registry = ToolRegistry()
    registry.register(Tool(name="boom", description="", params={}, handler=_boom, timeout_seconds=1.0))
    harness = AgentHarness(agent_id="agent-6", archetype=AgentArchetype.RESEARCH, memory_collection="x", allowed_tools=("boom",))

    result = registry.call("boom", {}, harness)
    assert result.ok is False
    assert "RuntimeError" in result.error


def test_tool_call_times_out_for_slow_handler():
    def _slow(**kwargs):
        time.sleep(2)
        return "too slow"

    registry = ToolRegistry()
    registry.register(Tool(name="slow", description="", params={}, handler=_slow, timeout_seconds=0.05))
    harness = AgentHarness(agent_id="agent-7", archetype=AgentArchetype.RESEARCH, memory_collection="x", allowed_tools=("slow",))

    result = registry.call("slow", {}, harness)
    assert result.ok is False
    assert "timed out" in result.error
