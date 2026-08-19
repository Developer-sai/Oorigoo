"""ReAct execution state for the Analyst archetype -- re-exports the
shared shape from app.services.react_core. Analyst doesn't need extra
state fields beyond the shared ReActState/AgentExecutionResult; this file
exists as its own module (rather than agents/analyst/base_agent.py just
importing react_core directly) so the archetype's state contract is
something you can point at and edit in this folder specifically, per
agent, without needing to also understand every other archetype's needs.
"""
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
