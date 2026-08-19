"""Standalone CLI: run the Human Review agent's pass-through against some
previous-step output text, independent of a full Oorigoo workflow run.

Usage:
    python run.py "The report text produced by the previous agent..."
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
    previous_output = sys.argv[1] if len(sys.argv) > 1 else "Some previous agent's output text."

    from app.services.agent_harness import build_harness

    config = _load_sibling("config")
    base_agent = _load_sibling("base_agent")

    agent = base_agent.build("cli-human-review", "Human Review Agent (CLI)")
    harness = build_harness("cli-human-review", config.ARCHETYPE, "cli-collection")

    result = agent.run("", "", previous_output, harness, None)  # no model call for this archetype

    print(f"Presented for human approval (valid={result.verification.is_valid}):\n")
    print(result.output)


if __name__ == "__main__":
    main()
