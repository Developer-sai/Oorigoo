"""Configuration for the Human Review archetype. Unlike every other
archetype, this one has no tools and no reasoning loop at all -- its real
job is to present whatever the previous agent produced for a human to
approve/modify/reject, unchanged. MAX_ITERATIONS=1 and an empty tool list
reflect that honestly rather than configuring a ReAct loop this archetype
never actually runs (see base_agent.py's run() override)."""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.schemas import AgentArchetype  # noqa: E402
from app.services.react_core import ReActConfig  # noqa: E402

ARCHETYPE = AgentArchetype.HUMAN_REVIEW
ALLOWED_TOOLS: tuple[str, ...] = ()
MAX_ITERATIONS = 1

REACT_CONFIG = ReActConfig(max_iterations=MAX_ITERATIONS, allowed_tool_names=ALLOWED_TOOLS)
