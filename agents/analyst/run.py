"""Standalone CLI: run the Analyst ReAct agent against a goal/context,
independent of a full Oorigoo workflow run -- for local testing and
inspection of this one archetype in isolation.

Usage:
    python run.py "Analyze this quarter's win rate trend" "Win rate dropped from 42% to 35% in Q3."
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))


def _load_sibling(name: str):
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(f"oorigoo_agents.{here.name}.{name}", here / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    goal = sys.argv[1] if len(sys.argv) > 1 else "Describe the goal for this run"
    context = sys.argv[2] if len(sys.argv) > 2 else ""

    from app.services.agent_harness import build_harness
    from app.services.llm_provider import get_provider_chain

    config = _load_sibling("config")
    base_agent = _load_sibling("base_agent")

    agent = base_agent.build("cli-analyst", "Analytics Agent (CLI)")
    harness = build_harness("cli-analyst", config.ARCHETYPE, "cli-collection")
    provider = get_provider_chain()

    result = agent.run(goal, "Apply standard KPI analysis best practices.", context, harness, provider.complete)

    print(f"Final output ({result.iterations_used} iteration(s), valid={result.verification.is_valid}):\n")
    print(result.output)
    if result.scratchpad:
        print("\nScratchpad:")
        for i, step in enumerate(result.scratchpad, 1):
            print(f"  [{i}] Thought: {step['thought']}")
            print(f"      Action: {step['action']} | Input: {step['action_input']}")
            print(f"      Observation: {step['observation']}")


if __name__ == "__main__":
    main()
