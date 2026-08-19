"""The Analyst archetype's real, executable ReAct agent -- a thin
subclass of the shared loop (app.services.react_core.BaseReActAgent).
Only what's genuinely Analyst-specific lives here: the lookup_kpi
tool-argument mapping needs this role's actual KPI list, which the
shared default can't know about.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.services.agent_harness import AgentHarness  # noqa: E402
from app.services.react_core import BaseReActAgent  # noqa: E402


def _load_sibling(name: str):
    """Loads a same-folder sibling module by file path with a unique,
    namespaced module name (oorigoo_agents.<archetype-dir>.<name>) -- the
    agents/ tree is a loose folder of sibling packages, not one real
    Python package, so a plain `from .config import X` relative import
    isn't available here; this is the same dynamic-load approach
    app.services.agent_loader already uses for agent.py, applied to a
    same-folder sibling instead of a cross-folder one."""
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(f"oorigoo_agents.{here.name}.{name}", here / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_config = _load_sibling("config")


class AnalystReActAgent(BaseReActAgent):
    def __init__(self, agent_id: str, agent_name: str, kpis: list[str] | None = None):
        super().__init__(agent_id, agent_name, _config.ARCHETYPE.value, _config.REACT_CONFIG)
        self.kpis = kpis or []

    def build_tool_args(self, action: str, action_input: str, harness: AgentHarness) -> dict:
        if action == "lookup_kpi":
            # action_input is the free-text keyword the model chose to
            # filter by; the real KPI list to filter comes from the role
            # this instance was built for (see build() below), not from
            # anything the model can see or invent.
            return {"kpis": self.kpis, "keyword": action_input}
        return super().build_tool_args(action, action_input, harness)


def build(agent_id: str, agent_name: str, kpis: list[str] | None = None) -> AnalystReActAgent:
    return AnalystReActAgent(agent_id, agent_name, kpis=kpis)
