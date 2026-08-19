import pytest

from app.core.schemas import AgentArchetype
from app.services import agent_tools, react_core
from app.services.agent_harness import build_harness
from app.services.react_core import AgentExecutionResult, BaseReActAgent, ReActConfig, parse_react_response

# ---------------------------------------------------------------------------
# parse_react_response -- pure function, no dependencies
# ---------------------------------------------------------------------------

def test_parses_a_well_formed_action_step():
    raw = "Thought: I should check memory first.\nAction: search_memory\nAction Input: refund policy"
    thought, action, action_input = parse_react_response(raw)
    assert thought == "I should check memory first."
    assert action == "search_memory"
    assert action_input == "refund policy"


def test_parses_a_final_answer_step():
    raw = "Thought: I have enough information now.\nAction: Final Answer\nAction Input: Here is the complete report."
    _thought, action, action_input = parse_react_response(raw)
    assert action is None
    assert action_input == "Here is the complete report."


def test_final_answer_token_is_case_and_spacing_insensitive():
    for token in ("Final Answer", "final_answer", "FINALANSWER", "final-answer"):
        raw = f"Thought: done.\nAction: {token}\nAction Input: The answer."
        _, action, action_input = parse_react_response(raw)
        assert action is None
        assert action_input == "The answer."


def test_unparseable_text_becomes_the_final_answer_verbatim():
    # This is exactly what the zero-dependency heuristic provider produces
    # -- plain bullet points, no ReAct formatting at all.
    raw = "Do the thing.\n- Some context bullet one\n- Some context bullet two"
    thought, action, action_input = parse_react_response(raw)
    assert action is None
    assert action_input == raw.strip()
    assert thought == ""


# ---------------------------------------------------------------------------
# BaseReActAgent.run() -- the actual loop, driven by a scripted fake
# provider_complete so behavior is fully deterministic and offline.
# ---------------------------------------------------------------------------

@pytest.fixture
def echo_tool():
    """Registers a real, temporary tool in the shared registry (matching
    how every other agent_tools test exercises the real global registry)
    so the loop's tool-calling path is proven against real ToolRegistry
    permission/validation/timeout machinery, not a stub."""
    def _handler(query: str) -> str:
        return f"observed:{query}"

    tool = agent_tools.Tool(
        name="echo_tool", description="test-only echo", params={"query": str}, required=("query",), handler=_handler,
    )
    agent_tools.registry.register(tool)
    yield "echo_tool"
    del agent_tools.registry._tools["echo_tool"]


def _harness_with_tools(archetype, tools: tuple[str, ...]):
    """build_harness() enforces the real, production per-archetype tool
    allow-list (agent_harness._ARCHETYPE_TOOLS) -- these loop-mechanics
    tests need a harness that explicitly grants a test-only tool instead,
    to test the loop in isolation from that separate permission table."""
    from app.services.agent_harness import AgentHarness

    return AgentHarness(agent_id="agent-x", archetype=archetype, memory_collection="collection-x", allowed_tools=tools)


def _scripted_provider(responses: list[str]):
    calls = {"n": 0}

    def _complete(prompt: str, context: str) -> str:
        i = min(calls["n"], len(responses) - 1)
        calls["n"] += 1
        return responses[i]

    _complete.call_count = lambda: calls["n"]
    return _complete


def test_immediate_final_answer_takes_one_iteration():
    harness = build_harness("agent-1", AgentArchetype.SPECIALIST, "collection-x")
    agent = BaseReActAgent("agent-1", "Test Agent", "specialist", ReActConfig(max_iterations=3, allowed_tool_names=()))
    provider = _scripted_provider(["Thought: easy.\nAction: Final Answer\nAction Input: The direct answer."])

    result = agent.run("Do the thing", "Instructions here", "some context", harness, provider)

    assert isinstance(result, AgentExecutionResult)
    assert result.output == "The direct answer."
    assert result.iterations_used == 1
    assert result.scratchpad == []
    assert result.verification.is_valid


def test_one_tool_call_then_final_answer(echo_tool):
    harness = _harness_with_tools(AgentArchetype.RESEARCH, (echo_tool,))
    agent = BaseReActAgent("agent-2", "Research Agent", "research", ReActConfig(max_iterations=3, allowed_tool_names=(echo_tool,)))
    provider = _scripted_provider([
        "Thought: I need more info.\nAction: echo_tool\nAction Input: refund policy",
        "Thought: Now I know enough.\nAction: Final Answer\nAction Input: Based on the observation, here's the report.",
    ])

    result = agent.run("Research the policy", "Instructions", "context", harness, provider)

    assert result.iterations_used == 2
    assert len(result.scratchpad) == 1
    assert result.scratchpad[0]["action"] == "echo_tool"
    assert result.scratchpad[0]["observation"] == "observed:refund policy"
    assert result.output == "Based on the observation, here's the report."


def test_disallowed_tool_produces_an_error_observation_and_continues(echo_tool):
    harness = build_harness("agent-3", AgentArchetype.RESEARCH, "collection-x")
    # echo_tool is NOT in allowed_tool_names here -- the agent should get
    # a clean error observation, not a crash, and get a chance to recover.
    agent = BaseReActAgent("agent-3", "Research Agent", "research", ReActConfig(max_iterations=3, allowed_tool_names=()))
    provider = _scripted_provider([
        "Thought: try the tool.\nAction: echo_tool\nAction Input: anything",
        "Thought: that didn't work, I'll answer directly.\nAction: Final Answer\nAction Input: Fallback answer.",
    ])

    result = agent.run("Goal", "Instructions", "context", harness, provider)

    assert result.scratchpad[0]["observation"].startswith("Error:")
    assert "not available" in result.scratchpad[0]["observation"]
    assert result.output == "Fallback answer."


def test_hits_iteration_cap_without_final_answer_falls_back_to_last_observation(echo_tool):
    harness = _harness_with_tools(AgentArchetype.RESEARCH, (echo_tool,))
    agent = BaseReActAgent("agent-4", "Research Agent", "research", ReActConfig(max_iterations=2, allowed_tool_names=(echo_tool,)))
    # Every response keeps calling the tool with a *different* input, so
    # the stuck-loop guard doesn't short-circuit this test before the cap does.
    provider = _scripted_provider([
        "Thought: t1.\nAction: echo_tool\nAction Input: query-one",
        "Thought: t2.\nAction: echo_tool\nAction Input: query-two",
        "Thought: t3.\nAction: echo_tool\nAction Input: query-three",
    ])

    result = agent.run("Goal", "Instructions", "context", harness, provider)

    assert result.iterations_used == 2  # capped, never reached a third call
    assert result.output == "observed:query-two"  # last observation, used as best-effort output


def test_stuck_loop_guard_breaks_on_identical_consecutive_observation(echo_tool):
    harness = _harness_with_tools(AgentArchetype.RESEARCH, (echo_tool,))
    agent = BaseReActAgent("agent-5", "Research Agent", "research", ReActConfig(max_iterations=5, allowed_tool_names=(echo_tool,)))
    provider = _scripted_provider([
        "Thought: t1.\nAction: echo_tool\nAction Input: same-query",
        "Thought: t2.\nAction: echo_tool\nAction Input: same-query",  # identical observation -> stuck
        "Thought: t3.\nAction: echo_tool\nAction Input: same-query",
    ])

    result = agent.run("Goal", "Instructions", "context", harness, provider)

    assert result.iterations_used == 2  # broke after the second (repeated) observation, not all 5
    assert len(result.scratchpad) == 2
    assert result.output == "observed:same-query"


def test_output_is_clamped_by_the_harness():
    from app.services.agent_harness import AgentHarness

    tiny_harness = AgentHarness(
        agent_id="agent-6", archetype=AgentArchetype.SPECIALIST, memory_collection="x",
        allowed_tools=(), max_output_chars=10,
    )
    agent = BaseReActAgent("agent-6", "Specialist", "specialist", ReActConfig(max_iterations=1))
    provider = _scripted_provider(["Thought: done.\nAction: Final Answer\nAction Input: This is a much longer answer than ten characters."])

    result = agent.run("Goal", "Instructions", "context", tiny_harness, provider)
    assert len(result.output) == 10


def test_default_build_tool_args_maps_known_tools_sensibly():
    harness = build_harness("agent-7", AgentArchetype.RESEARCH, "team-x")
    agent = BaseReActAgent("agent-7", "Research Agent", "research", ReActConfig())
    assert agent.build_tool_args("search_memory", "some query", harness) == {
        "collection": "team-x", "query": "some query", "n_results": 3,
    }
    assert agent.build_tool_args("web_search", "some query", harness) == {"query": "some query"}
    assert agent.build_tool_args("impact_analysis", "some rule", harness) == {"label": "some rule", "kind": "rule"}


def test_build_prompt_includes_scratchpad_history():
    agent = BaseReActAgent("agent-8", "Research Agent", "research", ReActConfig(allowed_tool_names=("web_search",)))
    state: react_core.ReActState = {
        "goal": "g", "context": "c",
        "scratchpad": [{"thought": "t1", "action": "web_search", "action_input": "q1", "observation": "o1"}],
        "final_output": "", "iterations_used": 1, "done": False,
    }
    prompt = agent.build_prompt(state, "Do the goal", "Follow instructions")
    assert "Research Agent" in prompt
    assert "web_search" in prompt
    assert "Observation: o1" in prompt
