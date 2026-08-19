"""The Human Review archetype's agent -- deliberately *not* a ReAct loop.
Its real job (matching app.services.workflow_engine's existing special
case for this archetype) is to present whatever the previous agent
produced for a human to approve/modify/reject, unchanged: no reasoning
step, no tool calls, no model call at all. Modeling this honestly (a
full run() override, not a 1-iteration loop dressed up to look the same
as every other archetype) matters more than uniformity for its own sake --
pretending this archetype "reasons" about anything would misrepresent
what it actually does."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.services.agent_harness import AgentHarness  # noqa: E402
from app.services.react_core import AgentExecutionResult, BaseReActAgent  # noqa: E402


def _load_sibling(name: str):
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(f"oorigoo_agents.{here.name}.{name}", here / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_config = _load_sibling("config")


class HumanReviewReActAgent(BaseReActAgent):
    def __init__(self, agent_id: str, agent_name: str):
        super().__init__(agent_id, agent_name, _config.ARCHETYPE.value, _config.REACT_CONFIG)

    def run(self, goal, instructions, context, harness: AgentHarness, provider_complete) -> AgentExecutionResult:
        """`context` here is expected to be the previous pipeline step's
        output (state["outputs"]["_latest"] in a live run) -- presented
        unchanged, exactly matching workflow_engine._make_node()'s
        existing `output = state["outputs"].get("_latest", "")` special
        case for this archetype."""
        from app.services import output_verifier

        output = harness.clamp_output(context)
        verification = output_verifier.verify(output, self.archetype_value)
        return AgentExecutionResult(output=output, scratchpad=[], iterations_used=0, verification=verification)


def build(agent_id: str, agent_name: str) -> HumanReviewReActAgent:
    return HumanReviewReActAgent(agent_id, agent_name)
