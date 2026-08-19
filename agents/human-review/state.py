"""Execution state for the Human Review archetype -- re-exports the
shared shape from app.services.react_core. iterations_used is always 0
and scratchpad always empty for this archetype (see base_agent.py):
there's no loop to record steps for."""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.services.react_core import (
    AgentExecutionResult,
    ReActState,
    ReActStep,
)

__all__ = ["AgentExecutionResult", "ReActState", "ReActStep"]
