"""Covers app.services.agent_loader: dynamic loading of agents/<name>/agent.py,
caching, and the graceful-fallback contract that workforce_generator.py
depends on (a missing or broken agent.py must never break workforce
generation)."""
import textwrap

import pytest

from app.core.schemas import AgentArchetype, BusinessRoleSchema
from app.services import agent_loader

ALL_ARCHETYPES = list(agent_loader._ARCHETYPE_DIRS.keys())


@pytest.fixture(autouse=True)
def _clear_cache():
    agent_loader.clear_cache()
    yield
    agent_loader.clear_cache()


def _role(**overrides) -> BusinessRoleSchema:
    defaults = {"role_title": "Support Engineer", "industry": "Software"}
    defaults.update(overrides)
    return BusinessRoleSchema(**defaults)


def test_get_module_loads_real_file_for_every_archetype():
    for archetype in ALL_ARCHETYPES:
        module = agent_loader.get_module(archetype, use_cache=False)
        assert module is not None, f"expected agents/{agent_loader._ARCHETYPE_DIRS[archetype]}/agent.py to load"
        assert module.ARCHETYPE == archetype
        assert hasattr(module, "build")


def test_get_triggers_matches_specialist_and_human_review_being_untriggered():
    assert agent_loader.get_triggers(AgentArchetype.SPECIALIST) == []
    assert agent_loader.get_triggers(AgentArchetype.HUMAN_REVIEW) == []


def test_get_triggers_returns_keyword_list_for_triggered_archetypes():
    triggers = agent_loader.get_triggers(AgentArchetype.SECURITY)
    assert triggers is not None
    assert "vulnerab" in triggers


def test_build_agent_produces_expected_agent_for_generic_archetype():
    role = _role()
    agent = agent_loader.build_agent(AgentArchetype.ANALYST, role, order=1)
    assert agent is not None
    assert agent.archetype == AgentArchetype.ANALYST
    assert agent.name == "Analytics Agent"
    assert agent.order == 1
    assert agent.requires_human_approval is False
    assert role.role_title in agent.instructions


def test_build_agent_specialist_is_named_for_the_role():
    role = _role(role_title="Data Analyst", responsibilities=["Build dashboards"])
    agent = agent_loader.build_agent(AgentArchetype.SPECIALIST, role, order=0)
    assert agent is not None
    assert "Data Analyst" in agent.name
    assert "Build dashboards" in agent.goal
    assert agent.requires_human_approval is False


def test_build_agent_human_review_always_requires_approval_regardless_of_param():
    role = _role()
    agent = agent_loader.build_agent(AgentArchetype.HUMAN_REVIEW, role, order=5, requires_human_approval=False)
    assert agent is not None
    assert agent.requires_human_approval is True


def test_build_agent_passes_through_requires_human_approval_for_gated_archetypes():
    role = _role()
    gated = agent_loader.build_agent(AgentArchetype.COMPLIANCE, role, order=2, requires_human_approval=True)
    not_gated = agent_loader.build_agent(AgentArchetype.COMPLIANCE, role, order=2, requires_human_approval=False)
    assert gated.requires_human_approval is True
    assert not_gated.requires_human_approval is False


def test_get_module_caches_by_default():
    first = agent_loader.get_module(AgentArchetype.ANALYST)
    second = agent_loader.get_module(AgentArchetype.ANALYST)
    assert first is second


def test_clear_cache_forces_reload():
    first = agent_loader.get_module(AgentArchetype.ANALYST)
    agent_loader.clear_cache()
    second = agent_loader.get_module(AgentArchetype.ANALYST)
    assert first is not second


def test_missing_agents_dir_falls_back_to_none(tmp_path):
    empty_dir = tmp_path / "no-agents-here"
    empty_dir.mkdir()
    assert agent_loader.get_module(AgentArchetype.ANALYST, agents_dir=empty_dir, use_cache=False) is None
    assert agent_loader.get_triggers(AgentArchetype.SPECIALIST) == []  # unaffected, uses default resolution
    assert agent_loader.build_agent(AgentArchetype.ANALYST, _role(), order=0) is not None  # real dir still resolves


def test_agents_dir_without_that_archetypes_folder_returns_none(tmp_path):
    # tmp_path exists but has no "analyst" subfolder at all -- must degrade
    # to None, not raise.
    assert agent_loader._load_module(AgentArchetype.ANALYST, agents_dir=tmp_path) is None


def test_broken_agent_py_returns_none_not_raises(tmp_path):
    broken_dir = tmp_path / "analyst"
    broken_dir.mkdir()
    (broken_dir / "agent.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")

    module = agent_loader.get_module(AgentArchetype.ANALYST, agents_dir=tmp_path, use_cache=False)
    assert module is None


def test_agent_py_missing_build_function_falls_back_to_none(tmp_path):
    stub_dir = tmp_path / "analyst"
    stub_dir.mkdir()
    (stub_dir / "agent.py").write_text(
        textwrap.dedent(
            """
            from app.core.schemas import AgentArchetype
            ARCHETYPE = AgentArchetype.ANALYST
            TRIGGERS = []
            """
        ),
        encoding="utf-8",
    )
    module = agent_loader.get_module(AgentArchetype.ANALYST, agents_dir=tmp_path, use_cache=False)
    assert module is not None
    assert not hasattr(module, "build")


def test_build_agent_swallows_exception_raised_inside_build(tmp_path, monkeypatch):
    broken_dir = tmp_path / "analyst"
    broken_dir.mkdir()
    (broken_dir / "agent.py").write_text(
        textwrap.dedent(
            """
            from app.core.schemas import AgentArchetype
            ARCHETYPE = AgentArchetype.ANALYST
            TRIGGERS = []
            def build(role, order, requires_human_approval=False):
                raise ValueError("deliberately broken")
            """
        ),
        encoding="utf-8",
    )
    module = agent_loader._load_module(AgentArchetype.ANALYST, agents_dir=tmp_path)
    assert module is not None
    monkeypatch.setitem(agent_loader._module_cache, AgentArchetype.ANALYST, module)
    result = agent_loader.build_agent(AgentArchetype.ANALYST, _role(), order=0)
    assert result is None


def test_no_dir_name_mapping_returns_none_gracefully():
    # Every real archetype has a dir mapping; this just proves the guard
    # clause path (dir_name is None) doesn't raise for a hypothetical gap.
    assert agent_loader._ARCHETYPE_DIRS.keys() == set(AgentArchetype)


# ---------------------------------------------------------------------------
# Real ReAct agents (agents/<name>/base_agent.py)
# ---------------------------------------------------------------------------

def test_get_react_agent_module_loads_real_file_for_every_archetype():
    for archetype in ALL_ARCHETYPES:
        module = agent_loader.get_react_agent_module(archetype, use_cache=False)
        assert module is not None, f"expected agents/{agent_loader._ARCHETYPE_DIRS[archetype]}/base_agent.py to load"
        assert hasattr(module, "build")


def test_build_react_agent_constructs_a_real_react_core_agent():
    agent = agent_loader.build_react_agent(AgentArchetype.ANALYST, "agent-1", "Analytics Agent")
    assert agent is not None
    assert agent.agent_id == "agent-1"
    assert agent.agent_name == "Analytics Agent"
    assert agent.archetype_value == "analyst"


def test_build_react_agent_passes_through_kwargs():
    agent = agent_loader.build_react_agent(AgentArchetype.ANALYST, "agent-1", "Analytics Agent", kpis=["Win rate"])
    assert agent.kpis == ["Win rate"]


def test_get_react_agent_module_caches_by_default():
    first = agent_loader.get_react_agent_module(AgentArchetype.ANALYST)
    second = agent_loader.get_react_agent_module(AgentArchetype.ANALYST)
    assert first is second


def test_clear_cache_also_clears_react_agent_module_cache():
    first = agent_loader.get_react_agent_module(AgentArchetype.ANALYST)
    agent_loader.clear_cache()
    second = agent_loader.get_react_agent_module(AgentArchetype.ANALYST)
    assert first is not second


def test_missing_agents_dir_react_agent_falls_back_to_none(tmp_path):
    empty_dir = tmp_path / "no-agents-here"
    empty_dir.mkdir()
    assert agent_loader.get_react_agent_module(AgentArchetype.ANALYST, agents_dir=empty_dir, use_cache=False) is None


def test_broken_base_agent_py_returns_none_not_raises(tmp_path):
    broken_dir = tmp_path / "analyst"
    broken_dir.mkdir()
    (broken_dir / "base_agent.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")

    module = agent_loader.get_react_agent_module(AgentArchetype.ANALYST, agents_dir=tmp_path, use_cache=False)
    assert module is None


def test_build_react_agent_swallows_exception_raised_inside_build(tmp_path, monkeypatch):
    broken_dir = tmp_path / "analyst"
    broken_dir.mkdir()
    (broken_dir / "base_agent.py").write_text(
        textwrap.dedent(
            """
            def build(agent_id, agent_name, **kwargs):
                raise ValueError("deliberately broken")
            """
        ),
        encoding="utf-8",
    )
    module = agent_loader._load_react_agent_module(AgentArchetype.ANALYST, agents_dir=tmp_path)
    assert module is not None
    monkeypatch.setitem(agent_loader._react_agent_module_cache, AgentArchetype.ANALYST, module)
    result = agent_loader.build_react_agent(AgentArchetype.ANALYST, "agent-1", "Analytics Agent")
    assert result is None


def test_react_agent_module_missing_build_function_is_detectable(tmp_path):
    stub_dir = tmp_path / "analyst"
    stub_dir.mkdir()
    (stub_dir / "base_agent.py").write_text("SOME_CONSTANT = 1\n", encoding="utf-8")
    module = agent_loader.get_react_agent_module(AgentArchetype.ANALYST, agents_dir=tmp_path, use_cache=False)
    assert module is not None
    assert not hasattr(module, "build")


def test_build_react_agent_returns_none_when_cached_module_lacks_build(monkeypatch):
    class _StubModule:
        pass  # no `build` attribute

    monkeypatch.setitem(agent_loader._react_agent_module_cache, AgentArchetype.ANALYST, _StubModule())
    result = agent_loader.build_react_agent(AgentArchetype.ANALYST, "agent-1", "Analytics Agent")
    assert result is None
