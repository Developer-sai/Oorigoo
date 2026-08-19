"""The Compliance archetype's real, executable ReAct agent -- a thin
subclass of the shared loop (app.services.react_core.BaseReActAgent). No
tool-argument override needed: search_memory/impact_analysis both use the
shared default mapping correctly for this archetype."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.services.react_core import BaseReActAgent  # noqa: E402


def _load_sibling(name: str):
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(f"oorigoo_agents.{here.name}.{name}", here / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_config = _load_sibling("config")


class ComplianceReActAgent(BaseReActAgent):
    def __init__(self, agent_id: str, agent_name: str):
        super().__init__(agent_id, agent_name, _config.ARCHETYPE.value, _config.REACT_CONFIG)


def build(agent_id: str, agent_name: str) -> ComplianceReActAgent:
    return ComplianceReActAgent(agent_id, agent_name)
