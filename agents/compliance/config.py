"""ReAct configuration for the Compliance archetype. ALLOWED_TOOLS mirrors
backend/app/services/agent_harness.py's _ARCHETYPE_TOOLS for
AgentArchetype.COMPLIANCE -- the harness there is still the authoritative
permission check at call time."""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.schemas import AgentArchetype  # noqa: E402
from app.services.react_core import ReActConfig  # noqa: E402

ARCHETYPE = AgentArchetype.COMPLIANCE
ALLOWED_TOOLS: tuple[str, ...] = ("search_memory", "impact_analysis")
MAX_ITERATIONS = 3

REACT_CONFIG = ReActConfig(max_iterations=MAX_ITERATIONS, allowed_tool_names=ALLOWED_TOOLS)
