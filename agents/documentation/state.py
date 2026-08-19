"""ReAct execution state for the Documentation archetype -- re-exports
the shared shape from app.services.react_core; no extra fields needed."""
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
