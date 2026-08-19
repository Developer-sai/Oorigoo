"""Loads each archetype's actual implementation from its own folder under
the repo-root `agents/` directory (`agents/<name>/agent.py`), alongside
that folder's `SKILL.md` (see app.services.skill_engine). Before this
module existed, every archetype's name/goal/instructions/rationale/
trigger-keywords lived as entries in Python dicts inside
workforce_generator.py -- functionally fine, but "the analyst agent's
code" wasn't a thing you could point at; it was scattered across five
dict lookups keyed by the same enum value.

Each `agent.py` exports:
    ARCHETYPE: AgentArchetype
    TRIGGERS: list[str]                 (empty for archetypes that are
                                          always included, not keyword-triggered)
    build(role, order, requires_human_approval=False) -> AgentDefinition

`requires_human_approval` is *computed by the caller* (workforce_generator.
py owns the risk-gating policy -- which archetypes get gated, at what risk
threshold) and passed in as a plain bool, rather than each agent.py
re-deriving it. This keeps policy in one place and avoids agent.py needing
to import workforce_generator.py back (which could otherwise set up an
import cycle, since workforce_generator.py is what triggers loading these
files in the first place).

Dynamic import (not a normal package import) because `agents/` sits
outside the `backend/app` package root by design -- it's a sibling of
`backend/`, shared with anything else that wants to read these SKILL.md/
agent.py pairs (the Skills Hub, external agentskills.io tooling), not
backend-internal. `importlib.util.spec_from_file_location` loads a file
directly by path, no sys.path manipulation, no module name collisions.

Resilience: workforce_generator.py falls back to its own built-in
name/goal/rationale/trigger tables for any archetype whose agent.py is
missing or fails to load/run -- this module only ever *adds* the
per-folder source of truth when it's actually present and working; its
absence is never a startup failure.

── Real ReAct execution (agents/<name>/base_agent.py) ──────────────────────
Separately, each archetype's `agents/<name>/base_agent.py` exports a real,
executable ReAct agent (app.services.react_core.BaseReActAgent subclass)
via `build(agent_id, agent_name, **kwargs) -> BaseReActAgent`.
`get_react_agent_module()`/`build_react_agent()` below load and construct
it the same dynamic-import, cache-then-fall-back way `get_module()`/
`build_agent()` do for `agent.py` -- app.services.workflow_engine uses
`build_react_agent()` for live execution, falling back to a single direct
LLM call (its pre-ReAct behavior) if a base_agent.py is missing or broken,
so a broken/absent file degrades a run's quality, never crashes it.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import importlib.util
import logging
from types import ModuleType
from typing import Any

from app.core import config
from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema

logger = logging.getLogger("oorigoo.agent_loader")

# Archetype -> its folder name under agents/. Mirrors app.services.skill_engine's
# directory layout exactly (agentskills.io's `name` spec forbids underscores,
# so root_cause/human_review become root-cause/human-review here).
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

_module_cache: dict[AgentArchetype, ModuleType | None] = {}


def _load_module(archetype: AgentArchetype, agents_dir=None) -> ModuleType | None:
    directory = agents_dir if agents_dir is not None else config.AGENTS_DIR
    if directory is None:
        return None

    dir_name = _ARCHETYPE_DIRS.get(archetype)
    if dir_name is None:
        return None

    agent_py = directory / dir_name / "agent.py"
    if not agent_py.is_file():
        return None

    try:
        spec = importlib.util.spec_from_file_location(f"oorigoo_agents.{dir_name}", agent_py)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:  # noqa: BLE001 - a broken agent.py must never break workforce generation
        logger.warning("failed to load agents/%s/agent.py -- falling back to built-in agent config", dir_name, exc_info=True)
        return None


def get_module(archetype: AgentArchetype, agents_dir=None, use_cache: bool = True) -> ModuleType | None:
    if use_cache and archetype in _module_cache:
        return _module_cache[archetype]
    module = _load_module(archetype, agents_dir)
    if use_cache:
        _module_cache[archetype] = module
    return module


def get_triggers(archetype: AgentArchetype) -> list[str] | None:
    module = get_module(archetype)
    triggers = getattr(module, "TRIGGERS", None) if module else None
    return list(triggers) if triggers is not None else None


def build_agent(
    archetype: AgentArchetype, role: BusinessRoleSchema, order: int, requires_human_approval: bool = False,
) -> AgentDefinition | None:
    """Returns the AgentDefinition built by this archetype's own agent.py,
    or None if no agent.py is loaded / it raised -- callers fall back to
    their own construction in that case."""
    module = get_module(archetype)
    if module is None or not hasattr(module, "build"):
        return None
    try:
        return module.build(role, order, requires_human_approval=requires_human_approval)
    except Exception:  # noqa: BLE001 - same resilience contract as _load_module
        logger.warning("agents/%s/agent.py's build() raised -- falling back to built-in agent config",
                        _ARCHETYPE_DIRS.get(archetype), exc_info=True)
        return None


def clear_cache() -> None:
    """Test/dev helper -- forces the next get_module()/get_react_agent_module()
    call to re-read from disk instead of returning a cached module."""
    _module_cache.clear()
    _react_agent_module_cache.clear()


# ---------------------------------------------------------------------------
# Real ReAct agents (agents/<name>/base_agent.py) -- see module docstring.
# ---------------------------------------------------------------------------

_react_agent_module_cache: dict[AgentArchetype, ModuleType | None] = {}


def _load_react_agent_module(archetype: AgentArchetype, agents_dir=None) -> ModuleType | None:
    directory = agents_dir if agents_dir is not None else config.AGENTS_DIR
    if directory is None:
        return None

    dir_name = _ARCHETYPE_DIRS.get(archetype)
    if dir_name is None:
        return None

    base_agent_py = directory / dir_name / "base_agent.py"
    if not base_agent_py.is_file():
        return None

    try:
        spec = importlib.util.spec_from_file_location(f"oorigoo_agents.{dir_name}.base_agent", base_agent_py)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:  # noqa: BLE001 - a broken base_agent.py must never break a live run
        logger.warning("failed to load agents/%s/base_agent.py -- falling back to a direct LLM call", dir_name, exc_info=True)
        return None


def get_react_agent_module(archetype: AgentArchetype, agents_dir=None, use_cache: bool = True) -> ModuleType | None:
    if use_cache and archetype in _react_agent_module_cache:
        return _react_agent_module_cache[archetype]
    module = _load_react_agent_module(archetype, agents_dir)
    if use_cache:
        _react_agent_module_cache[archetype] = module
    return module


def build_react_agent(archetype: AgentArchetype, agent_id: str, agent_name: str, **kwargs: Any):
    """Returns this archetype's real, executable ReAct agent (see
    react_core.BaseReActAgent), or None if no base_agent.py is loaded / it
    raised -- callers fall back to a plain direct LLM call in that case."""
    module = get_react_agent_module(archetype)
    if module is None or not hasattr(module, "build"):
        return None
    try:
        return module.build(agent_id, agent_name, **kwargs)
    except Exception:  # noqa: BLE001 - same resilience contract as build_agent
        logger.warning("agents/%s/base_agent.py's build() raised -- falling back to a direct LLM call",
                        _ARCHETYPE_DIRS.get(archetype), exc_info=True)
        return None
