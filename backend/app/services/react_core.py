"""The real ReAct (Reasoning + Acting) loop: Thought -> Action -> Observation,
repeated until the model produces a Final Answer or the iteration budget
runs out. This is the one canonical implementation of that loop -- every
archetype's `agents/<name>/base_agent.py` subclasses `BaseReActAgent` from
here rather than reimplementing the loop mechanics itself, so the loop has
a single source of truth even though each archetype still owns its own
config.py/state.py/base_agent.py/run.py files.

── Why this is a real upgrade over the previous loop ──────────────────────
app.services.workflow_engine's node executor previously did: call the
model once, verify the output, and on failure blindly retry the *whole*
call with an error note appended (up to 2x) -- the model never decided to
call a tool mid-generation and react to what it got back; tools were only
ever pre-fetched into context before the single LLM call. This loop lets
the model genuinely choose an action (a real registered tool from
app.services.agent_tools, permission-gated by the same AgentHarness as
before), see the observation, and reason again before committing to a
final answer.

── Honesty about the default provider ──────────────────────────────────────
Oorigoo's zero-dependency default (HeuristicProvider) has no idea what
"Thought:/Action:/Action Input:" formatting means -- it just returns bullet
points from context. parse_react_response() handles that gracefully: a
response that doesn't parse as a Thought/Action block is treated as an
immediate Final Answer, so the loop still terminates correctly (in one
iteration, with no tool calls) on the free default. True multi-step
tool-calling reasoning is what a real instruction-following model
(OpenAI/Anthropic/Ollama/OpenRouter) produces when actually configured --
this loop doesn't fake that capability into existence for a model that
doesn't have it.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from app.services import agent_tools, output_verifier
from app.services.agent_harness import AgentHarness


class ReActStep(TypedDict):
    thought: str
    action: str | None
    action_input: str | None
    observation: str | None


class ReActState(TypedDict):
    goal: str
    context: str
    scratchpad: list[ReActStep]
    final_output: str
    iterations_used: int
    done: bool


@dataclass(frozen=True)
class ReActConfig:
    """Per-archetype tunables -- each agents/<name>/config.py builds one
    of these. Three independent stop conditions bound the loop: a parsed
    Final Answer, the iteration cap, or (same stuck-loop guard the old
    self-correction loop used) two consecutive identical observations."""

    max_iterations: int = 3
    allowed_tool_names: tuple[str, ...] = ()
    system_prompt_template: str = (
        "You are {agent_name}. Goal: {goal}\nInstructions: {instructions}\n\n"
        "Respond using exactly this format for every step:\n"
        "Thought: <your reasoning about what to do next>\n"
        "Action: <one of [{tool_names}], or \"Final Answer\">\n"
        "Action Input: <the input for that action, or your complete answer if Action is \"Final Answer\">\n"
    )


@dataclass
class AgentExecutionResult:
    output: str
    scratchpad: list[ReActStep] = field(default_factory=list)
    iterations_used: int = 0
    verification: output_verifier.VerificationResult | None = None


_THOUGHT_RE = re.compile(r"Thought:\s*(.+?)(?=\n\s*Action:|\Z)", re.DOTALL | re.IGNORECASE)
_ACTION_RE = re.compile(r"Action:\s*(.+?)(?=\n\s*Action Input:|\Z)", re.DOTALL | re.IGNORECASE)
_ACTION_INPUT_RE = re.compile(r"Action Input:\s*(.+)", re.DOTALL | re.IGNORECASE)
_FINAL_ANSWER_TOKENS = {"finalanswer", "final_answer", "final-answer", "none", "done"}
# A real tool name is a short bare identifier ("search_memory"). Rejects
# two failure modes seen in practice: the zero-dependency heuristic
# provider echoes the *prompt itself* back verbatim (see
# HeuristicProvider.complete()), so a naive parser reads the prompt's own
# unfilled "Action: <one of [...]>" template syntax as if it were a real
# model-chosen action; and a real LLM occasionally wraps the tool name in
# a full sentence instead of a bare identifier. Either way, this isn't a
# genuine tool-call attempt and must fall through to final-answer instead.
_ACTION_LOOKS_LIKE_A_REAL_TOOL_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\- ]{0,39}$")


def parse_react_response(raw: str) -> tuple[str, str | None, str]:
    """Returns (thought, action, action_input_or_final_answer).
    `action` is None whenever this step is a final answer -- either
    because the response explicitly says `Action: Final Answer`, because
    it doesn't parse as a Thought/Action block at all (the zero-dependency
    heuristic provider's normal output, or any other non-ReAct-formatted
    response), or because the "action" text doesn't look like a real tool
    name (see regex above) -- in every case, the raw text becomes the
    final answer rather than being silently discarded or misread."""
    action_match = _ACTION_RE.search(raw)
    thought_match = _THOUGHT_RE.search(raw)
    thought = thought_match.group(1).strip() if thought_match else ""

    if not action_match:
        return thought, None, raw.strip()

    action = action_match.group(1).strip().strip('"').strip("'")
    input_match = _ACTION_INPUT_RE.search(raw)
    action_input = input_match.group(1).strip() if input_match else ""

    if action.lower().replace(" ", "").replace("-", "").replace("_", "") in _FINAL_ANSWER_TOKENS:
        return thought, None, action_input or raw.strip()

    if not _ACTION_LOOKS_LIKE_A_REAL_TOOL_NAME_RE.match(action):
        return thought, None, raw.strip()

    return thought, action, action_input


class BaseReActAgent:
    """The loop lives here, once. Each archetype's base_agent.py defines a
    thin subclass identifying itself (agent_name/archetype) and, only
    where a tool's parameters genuinely differ from the default mapping,
    overriding `build_tool_args`."""

    def __init__(self, agent_id: str, agent_name: str, archetype_value: str, config: ReActConfig):
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.archetype_value = archetype_value
        self.config = config

    def build_prompt(self, state: ReActState, goal: str, instructions: str) -> str:
        tool_names = ", ".join(self.config.allowed_tool_names) or "none available"
        system = self.config.system_prompt_template.format(
            agent_name=self.agent_name, goal=goal, instructions=instructions, tool_names=tool_names,
        )
        if not state["scratchpad"]:
            return system
        history = "\n".join(
            f"Thought: {s['thought']}\nAction: {s['action']}\nAction Input: {s['action_input']}\nObservation: {s['observation']}"
            for s in state["scratchpad"]
        )
        return f"{system}\n\n{history}\n"

    def build_tool_args(self, action: str, action_input: str, harness: AgentHarness) -> dict:
        """Default free-text-input -> tool-parameter mapping for the
        built-in tools. Override in an archetype's own base_agent.py
        subclass for a tool whose real signature needs more than this."""
        if action == "search_memory":
            return {"collection": harness.memory_collection, "query": action_input, "n_results": 3}
        if action == "web_search":
            return {"query": action_input}
        if action == "impact_analysis":
            return {"label": action_input, "kind": "rule"}
        if action == "lookup_kpi":
            return {"kpis": [], "keyword": action_input}
        return {"query": action_input}

    def run(
        self, goal: str, instructions: str, context: str, harness: AgentHarness,
        provider_complete: Callable[[str, str], str],
    ) -> AgentExecutionResult:
        state: ReActState = {
            "goal": goal, "context": context, "scratchpad": [], "final_output": "", "iterations_used": 0, "done": False,
        }
        previous_observation: str | None = None

        for iteration in range(max(1, self.config.max_iterations)):
            state["iterations_used"] = iteration + 1
            prompt = self.build_prompt(state, goal, instructions)
            raw = provider_complete(prompt, context)
            # The zero-dependency heuristic provider echoes its input prompt
            # verbatim before appending its actual (bullet-point) content --
            # strip that echo so a plain-English ReAct instructional prompt
            # never surfaces as if it were the agent's own answer. A no-op
            # for any real LLM, which doesn't echo the prompt back.
            stripped_prompt = prompt.strip()
            if raw.startswith(stripped_prompt):
                raw = raw[len(stripped_prompt):].strip()
            thought, action, action_input = parse_react_response(raw)

            if action is None:
                state["final_output"] = action_input
                state["done"] = True
                break

            if action not in self.config.allowed_tool_names or not harness.can_use_tool(action):
                observation = f"Error: tool '{action}' is not available to this agent."
            else:
                tool_args = self.build_tool_args(action, action_input, harness)
                result = agent_tools.registry.call(action, tool_args, harness)
                observation = str(result.output) if result.ok else f"Error: {result.error}"

            # Stuck-loop guard: an identical observation twice in a row
            # means another iteration won't produce new information either.
            if observation == previous_observation:
                state["scratchpad"].append({"thought": thought, "action": action, "action_input": action_input, "observation": observation})
                state["final_output"] = observation
                break
            previous_observation = observation

            state["scratchpad"].append({"thought": thought, "action": action, "action_input": action_input, "observation": observation})

        if not state["done"] and not state["final_output"]:
            last = state["scratchpad"][-1] if state["scratchpad"] else None
            state["final_output"] = (last["observation"] if last else "") or "No final answer produced within the iteration budget."

        output = harness.clamp_output(state["final_output"])
        verification = output_verifier.verify(output, self.archetype_value)
        return AgentExecutionResult(
            output=output, scratchpad=state["scratchpad"], iterations_used=state["iterations_used"], verification=verification,
        )
