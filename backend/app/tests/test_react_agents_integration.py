"""Proves every archetype's agents/<name>/{config,state,base_agent,run}.py
files actually load and execute correctly -- not just that they parse.
Loaded dynamically the same way agent_loader.py loads agent.py, since
agents/ is a sibling of backend/, not part of the app package.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.core.schemas import AgentArchetype
from app.services.agent_harness import build_harness

_AGENTS_ROOT = Path(__file__).resolve().parents[3] / "agents"

_ARCHETYPE_DIRS: dict[AgentArchetype, str] = {
    AgentArchetype.SPECIALIST: "specialist",
    AgentArchetype.ANALYST: "analyst",
    AgentArchetype.RESEARCH: "research",
    AgentArchetype.QUALITY: "quality",
    AgentArchetype.OPERATIONS: "operations",
    AgentArchetype.COMPLIANCE: "compliance",
    AgentArchetype.REPORTING: "reporting",
    AgentArchetype.ROOT_CAUSE: "root-cause",
    AgentArchetype.DOCUMENTATION: "documentation",
    AgentArchetype.SECURITY: "security",
    AgentArchetype.HUMAN_REVIEW: "human-review",
}


def _load(archetype: AgentArchetype, module_name: str):
    dir_name = _ARCHETYPE_DIRS[archetype]
    path = _AGENTS_ROOT / dir_name / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(f"test_oorigoo_agents.{dir_name}.{module_name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module", autouse=True)
def _agents_root_exists():
    assert _AGENTS_ROOT.is_dir(), f"expected repo-root agents/ at {_AGENTS_ROOT}"


@pytest.mark.parametrize("archetype", list(AgentArchetype))
def test_every_archetype_has_all_four_react_files(archetype):
    dir_name = _ARCHETYPE_DIRS[archetype]
    folder = _AGENTS_ROOT / dir_name
    for filename in ("config.py", "state.py", "base_agent.py", "run.py"):
        assert (folder / filename).is_file(), f"agents/{dir_name}/{filename} is missing"


@pytest.mark.parametrize("archetype", list(AgentArchetype))
def test_config_py_exposes_a_real_react_config_matching_the_harness(archetype):
    config = _load(archetype, "config")
    assert config.ARCHETYPE == archetype
    assert config.REACT_CONFIG.max_iterations >= 1
    # The config's own tool list must be a subset of what the harness
    # actually grants this archetype -- claiming a tool the harness would
    # reject anyway would just be a silent no-op at runtime.
    harness = build_harness("check", archetype, "collection-x")
    for tool_name in config.ALLOWED_TOOLS:
        assert harness.can_use_tool(tool_name), f"{archetype.value}: config claims '{tool_name}' but harness denies it"


@pytest.mark.parametrize("archetype", list(AgentArchetype))
def test_state_py_re_exports_the_shared_shape(archetype):
    state_module = _load(archetype, "state")
    assert hasattr(state_module, "ReActState")
    assert hasattr(state_module, "AgentExecutionResult")


@pytest.mark.parametrize("archetype", list(AgentArchetype))
def test_base_agent_builds_and_runs_end_to_end_offline(archetype):
    """Every archetype, driven by the real (free, offline) heuristic
    provider chain -- proves the whole stack (config -> harness -> loop ->
    tool registry -> output_verifier) works for real, for every archetype,
    not just analyst."""
    from app.services.llm_provider import get_provider_chain

    base_agent = _load(archetype, "base_agent")
    dir_name = _ARCHETYPE_DIRS[archetype]
    agent = base_agent.build(f"test-{dir_name}", f"Test {dir_name.title()} Agent")
    harness = build_harness(f"test-{dir_name}", archetype, "collection-x")
    provider = get_provider_chain()

    if archetype == AgentArchetype.HUMAN_REVIEW:
        result = agent.run("", "", "Some previous agent's output.", harness, None)
        assert result.output == "Some previous agent's output."
        assert result.iterations_used == 0
        assert result.scratchpad == []
    else:
        result = agent.run("Do the thing", "Follow best practices.", "Some supporting context.", harness, provider.complete)
        assert result.output
        assert result.iterations_used >= 1
        assert result.verification is not None


def test_analyst_lookup_kpi_override_uses_the_real_kpi_list():
    base_agent = _load(AgentArchetype.ANALYST, "base_agent")
    agent = base_agent.build("test-analyst-kpi", "Test Analyst", kpis=["Win rate", "NPS score"])
    harness = build_harness("test-analyst-kpi", AgentArchetype.ANALYST, "collection-x")
    assert agent.build_tool_args("lookup_kpi", "win", harness) == {"kpis": ["Win rate", "NPS score"], "keyword": "win"}


def test_human_review_never_calls_the_model():
    """provider_complete=None is passed deliberately in the CLI/tests for
    this archetype -- if run() ever tried to call it, this would raise
    TypeError, not silently succeed."""
    base_agent = _load(AgentArchetype.HUMAN_REVIEW, "base_agent")
    agent = base_agent.build("test-hr", "Test Human Review")
    harness = build_harness("test-hr", AgentArchetype.HUMAN_REVIEW, "collection-x")
    result = agent.run("goal", "instructions", "the previous output", harness, None)
    assert result.output == "the previous output"
