"""State graph engine: models each agent's *real* LangGraph execution
lifecycle as an explicit, inspectable node/edge graph -- not an invented
diagram, but the literal control flow that app.services.workflow_engine's
`_make_node()` closure runs for every non-human-review archetype, split
into 10 named states and annotated with the actual services each one
invokes (agent_harness, agent_tools, skill_engine, learning,
output_verifier, cost_ledger, tracing). The Human Review archetype gets
its own, much simpler 3-state graph, because its real node body really is
just `output = state["outputs"].get("_latest", "")` -- modeling it with
the same 10 states as every other archetype would be fiction, not a
diagram of what actually runs.

Also builds the team-level workforce pipeline graph -- the same
agent-to-agent sequencing + `interrupt_before` shape that
app.services.workflow_engine._build_graph() compiles into a real
LangGraph StateGraph.

Reuses existing infrastructure rather than reinventing it:
- app.services.diagram_layout.sugiyama_layout for x/y node coordinates
  (the same layered-DAG layout used for org-chart diagrams) plus its
  Mermaid renderer/validator for the Mermaid export.
- app.services.langgraph_code_generator's repr()-safe code-generation
  pattern (every dynamic string embedded via repr(), ast.parse() self-
  check before returning) for the standalone .py export.
- app.services.cost_ledger.knapsack_select / count_tokens for the real
  0/1 knapsack context-packing step, both in the graph description and
  in the bundled standalone export.
"""
from __future__ import annotations

import ast
import itertools
import time
from dataclasses import dataclass
from typing import Any

from app.core.sanitize import sanitize_text, wrap_as_context
from app.core.schemas import AgentArchetype, AgentDefinition, BusinessRoleSchema, WorkforceTeam
from app.services import (
    agent_harness,
    agent_tools,
    cost_ledger,
    diagram_layout,
    learning,
    output_verifier,
    skill_engine,
    workforce_generator,
)

_DEMO_ROLE = BusinessRoleSchema(
    role_title="Sample Role",
    industry="General",
    responsibilities=["Handle the role's core day-to-day responsibilities", "Coordinate with stakeholders"],
    kpis=["Cycle time", "Accuracy rate"],
    business_rules=["Follow standard company policy"],
    risks=["Manual error under time pressure"],
    required_skills=["Domain expertise"],
)


# ---------------------------------------------------------------------------
# State templates -- one entry per node in an agent's internal execution
# graph, each grounded in the exact function(s) workflow_engine._make_node
# calls at that point. `handler_code` is a short, real, standalone-runnable
# excerpt (not the literal backend source, which depends on backend-only
# imports) demonstrating the same logic.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StateNodeSpec:
    id: str
    label: str
    category: str
    description: str
    services: tuple[str, ...]
    input_schema: dict[str, str]
    output_schema: dict[str, str]
    handler_code: str


_GENERIC_STATE_TEMPLATE: tuple[StateNodeSpec, ...] = (
    StateNodeSpec(
        id="budget_gate", label="Team Budget Check", category="control",
        description="Halts the run before any spend if this team's monthly budget cap is already exceeded.",
        services=("app.services.team_budget.is_exceeded",),
        input_schema={"team_id": "str"}, output_schema={"budget_ok": "bool"},
        handler_code=(
            "if team_budget.is_exceeded(team_id):\n"
            "    raise BudgetExceededError(team_id)"
        ),
    ),
    StateNodeSpec(
        id="context_retrieval", label="Context Knapsack Retrieval", category="context",
        description=(
            "Fetches candidate context chunks from this team's memory store, then 0/1-knapsack-packs "
            "the ones that fit the harness's token budget by relevance rank -- not a flat top-N cutoff."
        ),
        services=("app.services.memory_store.query", "app.services.cost_ledger.knapsack_select", "app.services.cost_ledger.count_tokens"),
        input_schema={"goal": "str", "collection": "str"}, output_schema={"context": "str", "tokens_used": "int"},
        handler_code=(
            "retrieved = memory_store.query(collection, goal, n_results=6)\n"
            "items = [(str(i), count_tokens(c), float(len(retrieved) - i)) for i, c in enumerate(retrieved)]\n"
            "selected = set(knapsack_select(items, budget=token_budget))\n"
            "context = \"\\n\".join(c for i, c in enumerate(retrieved) if str(i) in selected)"
        ),
    ),
    StateNodeSpec(
        id="context_sanitization", label="Context Sanitization & Clamping", category="context",
        description=(
            "Uploaded documents and stored memory are untrusted input from the model's perspective -- "
            "sanitized and hard-clamped to the harness's max_context_chars before ever reaching a prompt."
        ),
        services=("app.core.sanitize.sanitize_text", "app.services.agent_harness.AgentHarness.clamp_context"),
        input_schema={"context": "str"}, output_schema={"context": "str"},
        handler_code="context = sanitize_text(harness.clamp_context(context), max_len=harness.max_context_chars)",
    ),
    StateNodeSpec(
        id="tool_resolution", label="Tool Resolution & Impact Analysis", category="tools",
        description=(
            "Archetypes whose harness grants a given tool (e.g. impact_analysis) get it invoked through "
            "the same permission-checked, schema-validated, timeboxed ToolRegistry every tool call goes through."
        ),
        services=("app.services.agent_harness.AgentHarness.can_use_tool", "app.services.agent_tools.ToolRegistry.call"),
        input_schema={"allowed_tools": "list[str]"}, output_schema={"tool_results": "list[dict]"},
        handler_code=(
            "if harness.can_use_tool(\"impact_analysis\"):\n"
            "    result = agent_tools.registry.call(\"impact_analysis\", {\"label\": rule}, harness)"
        ),
    ),
    StateNodeSpec(
        id="skill_activation", label="Skill Progressive Disclosure", category="skills",
        description=(
            "Matches this task's prompt+context against every registered skill's *description only* "
            "(agentskills.io progressive disclosure) -- only skills clearing the relevance threshold "
            "get their full SKILL.md body loaded into context."
        ),
        services=("app.services.skill_engine.activate_skills_for_task", "app.services.skill_engine.skill_body_for_prompt"),
        input_schema={"archetype": "str", "prompt": "str"}, output_schema={"active_skills": "list[str]"},
        handler_code=(
            "for activation in skill_engine.activate_skills_for_task(archetype, goal, context):\n"
            "    context += skill_engine.skill_body_for_prompt(activation.skill_id)[:1500]"
        ),
    ),
    StateNodeSpec(
        id="learning_retrieval", label="Past Corrections Retrieval", category="learning",
        description=(
            "Retrieves past human corrections for this archetype+industry, ranked by cosine similarity "
            "to the current context (falling back to recency for records with no stored embedding)."
        ),
        services=("app.services.learning.corrections_for",),
        input_schema={"archetype": "str", "industry": "str"}, output_schema={"corrections": "list[str]"},
        handler_code="past_corrections = learning.corrections_for(archetype, industry, context=context)",
    ),
    StateNodeSpec(
        id="prompt_synthesis", label="Prompt Assembly", category="prompt",
        description="Assembles the final prompt: agent name + goal + instructions, plus any retry note from a prior failed verification.",
        services=(), input_schema={"goal": "str", "instructions": "str"}, output_schema={"prompt": "str"},
        handler_code='prompt = f"[{agent.name}] Goal: {agent.goal}\\nInstructions: {agent.instructions}"',
    ),
    StateNodeSpec(
        id="model_inference", label="Cached Model Inference", category="inference",
        description=(
            "Checks the content-addressed response cache (SHA-256 of archetype+prompt+context) before "
            "invoking the routed model provider -- an identical step already executed returns instantly."
        ),
        services=("app.services.content_cache.ContentAddressedCache", "app.services.llm_provider.ProviderInvoker.complete", "app.services.model_router.route"),
        input_schema={"prompt": "str", "context": "str"}, output_schema={"output": "str"},
        handler_code=(
            "cached = response_cache.get(cache_key)\n"
            "output = cached if cached is not None else provider.complete(prompt, context)"
        ),
    ),
    StateNodeSpec(
        id="output_verification", label="Output Verification & Bounded Self-Correction", category="verification",
        description=(
            "Checks the output for empty/short text, unresolved placeholders, and broken code/JSON blocks. "
            "An invalid result re-enters Model Inference with an explicit correction note, up to 2 retries "
            "-- three independent stop conditions (valid, stuck-identical-retry, or iteration cap) guarantee termination."
        ),
        services=("app.services.output_verifier.verify",),
        input_schema={"output": "str"}, output_schema={"is_valid": "bool", "score": "float", "issues": "list[str]"},
        handler_code=(
            "verification = output_verifier.verify(output, archetype)\n"
            "if not verification.is_valid and iteration < MAX_SELF_CORRECTION_ITERATIONS:\n"
            "    iteration += 1  # loop back to model_inference with a retry note"
        ),
    ),
    StateNodeSpec(
        id="state_emit", label="Output Clamping & Telemetry Emit", category="telemetry",
        description=(
            "Hard-clamps the final output to the harness's max_output_chars, closes this step's tracing "
            "span (app.services.tracing), and broadcasts a step_finished event over the run's WebSocket."
        ),
        services=("app.services.agent_harness.AgentHarness.clamp_output", "app.services.tracing.finish_span", "app.services.ws_manager.manager.broadcast"),
        input_schema={"output": "str"}, output_schema={"output": "str"},
        handler_code=(
            "output = harness.clamp_output(output)\n"
            "tracing.finish_span(span, status=\"complete\", output_text=output)"
        ),
    ),
)

_HUMAN_REVIEW_STATE_TEMPLATE: tuple[StateNodeSpec, ...] = (
    StateNodeSpec(
        id="pass_through", label="Pass Through Latest Output", category="control",
        description=(
            "Human Review's real node body does none of the generic pipeline (no budget check, no "
            "context retrieval, no tools, no skills, no learning, no model call, no verification) -- "
            "it simply reads whatever the previous agent produced, unchanged."
        ),
        services=(), input_schema={}, output_schema={"output": "str"},
        handler_code='output = state["outputs"].get("_latest", "")',
    ),
    StateNodeSpec(
        id="state_emit", label="Output Clamping & Telemetry Emit", category="telemetry",
        description="Same telemetry step every archetype ends on: tracing span closed, step_finished broadcast.",
        services=("app.services.tracing.finish_span", "app.services.ws_manager.manager.broadcast"),
        input_schema={"output": "str"}, output_schema={"output": "str"},
        handler_code='tracing.finish_span(span, status="complete", output_text=output)',
    ),
)

_GOVERNANCE_GATE = StateNodeSpec(
    id="human_governance_gate", label="Human Governance Gate", category="governance",
    description=(
        "This agent is flagged requires_human_approval=True, so the *team-level* LangGraph is compiled "
        "with interrupt_before=[this agent's id] -- execution pauses before this node runs at all, and "
        "only resumes (into the sequence below) once a human approves, modifies, or rejects the prior "
        "step's recommendation via the Governance Console."
    ),
    services=("langgraph.graph.StateGraph.compile(interrupt_before=...)", "app.services.governance.create_request"),
    input_schema={"requires_human_approval": "bool"}, output_schema={"decision": "str"},
    handler_code="interrupt_before = [a.id for a in ordered if a.requires_human_approval]",
)


def _spec_to_node(agent_id: str, spec: StateNodeSpec, context: dict[str, Any]) -> dict:
    return {
        "id": f"{agent_id}:{spec.id}",
        "state_id": spec.id,
        "label": spec.label,
        "category": spec.category,
        "description": spec.description.format(**context) if "{" in spec.description else spec.description,
        "services": list(spec.services),
        "input_schema": spec.input_schema,
        "output_schema": spec.output_schema,
        "handler_code": spec.handler_code,
    }


def _template_for(archetype: AgentArchetype) -> tuple[StateNodeSpec, ...]:
    return _HUMAN_REVIEW_STATE_TEMPLATE if archetype == AgentArchetype.HUMAN_REVIEW else _GENERIC_STATE_TEMPLATE


def build_agent_state_graph(
    agent: AgentDefinition, role: BusinessRoleSchema | None = None, team_id: str | None = None,
) -> dict:
    """The full internal execution graph for one agent: 10 states (3 for
    Human Review) plus a conditional Human Governance Gate if this agent's
    requires_human_approval is True, in the exact order workflow_engine's
    node() closure runs them."""
    role = role or _DEMO_ROLE
    harness = agent_harness.build_harness(agent.id, agent.archetype, f"team-{team_id or 'demo'}")
    template = _template_for(agent.archetype)

    context = {
        "allowed_tools": ", ".join(harness.allowed_tools) or "none",
        "max_context_chars": harness.max_context_chars,
        "max_output_chars": harness.max_output_chars,
    }

    nodes: list[dict] = []
    edges: list[dict] = []

    prior_id: str | None = None
    if agent.requires_human_approval:
        gate_node = _spec_to_node(agent.id, _GOVERNANCE_GATE, context)
        nodes.append(gate_node)
        prior_id = gate_node["id"]

    for i, spec in enumerate(template):
        node = _spec_to_node(agent.id, spec, context)
        nodes.append(node)
        if prior_id is not None:
            edges.append({
                "source": prior_id, "target": node["id"],
                "relation": "interrupt: awaiting approval" if prior_id.endswith(":human_governance_gate") else "",
                "kind": "interrupt" if prior_id.endswith(":human_governance_gate") else "sequential",
            })
        prior_id = node["id"]

        # The bounded self-correction retry loop: output_verification can
        # send execution back to model_inference, up to the iteration cap.
        if spec.id == "output_verification":
            model_node_id = f"{agent.id}:model_inference"
            edges.append({
                "source": node["id"], "target": model_node_id,
                "relation": "invalid (retry < 2)", "kind": "retry",
            })

    node_ids = [n["id"] for n in nodes]
    edge_pairs = [(e["source"], e["target"]) for e in edges if e["kind"] != "retry"]
    positions = diagram_layout.sugiyama_layout(node_ids, edge_pairs)
    for n in nodes:
        x, y = positions.get(n["id"], (0.0, 0.0))
        n["x"], n["y"] = x, y

    return {
        "agent_id": agent.id,
        "agent_name": agent.name,
        "archetype": agent.archetype.value,
        "goal": agent.goal,
        "instructions": agent.instructions,
        "rationale": agent.rationale,
        "requires_human_approval": agent.requires_human_approval,
        "allowed_tools": list(harness.allowed_tools),
        "max_context_chars": harness.max_context_chars,
        "max_output_chars": harness.max_output_chars,
        "state_schema": {"run_id": "str", "outputs": "dict[str, str]", "context": "str"},
        "nodes": nodes,
        "edges": edges,
    }


def build_archetype_state_graph(archetype: AgentArchetype, risk_gated_approval: bool = False) -> dict:
    """The state graph for any of the 11 built-in archetypes, built from a
    representative demo role (there's no real WorkforceTeam to draw an
    agent from when just browsing archetypes, e.g. from the Skills Hub)."""
    agent = workforce_generator.build_agent_for_archetype(
        archetype, _DEMO_ROLE, order=0, risk_gated_approval=risk_gated_approval,
    )
    return build_agent_state_graph(agent, _DEMO_ROLE, team_id=None)


def build_workforce_state_graph(team: WorkforceTeam, include_agent_graphs: bool = True) -> dict:
    """The team-level pipeline graph: the same agent-to-agent sequencing +
    interrupt_before shape app.services.workflow_engine._build_graph()
    compiles into a real LangGraph StateGraph, plus (optionally) each
    agent's own internal state graph embedded by id."""
    ordered = sorted(team.agents, key=lambda a: a.order)
    if not ordered:
        return {"team_id": team.id, "team_name": team.name, "nodes": [], "edges": [], "agent_graphs": {}}

    nodes = [{
        "id": "__start__", "label": "START", "category": "control", "order": -1,
        "requires_human_approval": False,
    }]
    for a in ordered:
        nodes.append({
            "id": a.id, "label": a.name, "category": a.archetype.value, "order": a.order,
            "requires_human_approval": a.requires_human_approval, "goal": a.goal,
        })

    terminal_id = "__end__"
    if team.integrations:
        nodes.append({
            "id": "__integrations__", "label": f"Ecosystem Integrations ({len(team.integrations)})",
            "category": "integration", "order": ordered[-1].order + 1, "requires_human_approval": False,
        })
    nodes.append({"id": terminal_id, "label": "END", "category": "control", "order": ordered[-1].order + 2, "requires_human_approval": False})

    edges = [{"source": "__start__", "target": ordered[0].id, "relation": "", "kind": "sequential"}]
    for prev, nxt in itertools.pairwise(ordered):
        edges.append({
            "source": prev.id, "target": nxt.id,
            "relation": "interrupt: awaiting approval" if nxt.requires_human_approval else "",
            "kind": "interrupt" if nxt.requires_human_approval else "sequential",
        })
    last_target = "__integrations__" if team.integrations else terminal_id
    edges.append({"source": ordered[-1].id, "target": last_target, "relation": "", "kind": "sequential"})
    if team.integrations:
        edges.append({"source": "__integrations__", "target": terminal_id, "relation": "", "kind": "sequential"})

    node_ids = [n["id"] for n in nodes]
    edge_pairs = [(e["source"], e["target"]) for e in edges]
    positions = diagram_layout.sugiyama_layout(node_ids, edge_pairs)
    for n in nodes:
        x, y = positions.get(n["id"], (0.0, 0.0))
        n["x"], n["y"] = x, y

    agent_graphs: dict[str, dict] = {}
    if include_agent_graphs:
        for a in ordered:
            agent_graphs[a.id] = build_agent_state_graph(a, team.source_role, team.id)

    return {
        "team_id": team.id, "team_name": team.name,
        "nodes": nodes, "edges": edges,
        "interrupt_before": [a.id for a in ordered if a.requires_human_approval],
        "agent_graphs": agent_graphs,
    }


# ---------------------------------------------------------------------------
# Standalone LangGraph Python export -- one agent's internal 10-state graph
# as a runnable script. Same repr()-safe embedding + ast.parse() self-check
# pattern as app.services.langgraph_code_generator (the whole-team exporter).
# ---------------------------------------------------------------------------

def _comment_safe(text: str, max_len: int = 160) -> str:
    return " ".join(text.split())[:max_len]


_CODE_HEADER = '''"""Standalone LangGraph agent: {safe_name} ({archetype})

Auto-generated by Oorigoo from this agent's real internal execution state
graph -- the same 10-state lifecycle (budget check, knapsack context
retrieval, sanitization, tool resolution, skill activation, past-
correction retrieval, prompt synthesis, cached model inference, bounded
self-correction verification, telemetry emit) that app.services.
workflow_engine runs for this agent inside Oorigoo itself, minus any
backend-only imports -- this file has zero external dependencies beyond
`langgraph` and runs fully offline (a bundled zero-dependency heuristic
responder stands in for a real model call).

Install once:  pip install langgraph
Run:           python {filename}
"""
from __future__ import annotations

import asyncio
import ast as _ast
import hashlib
import json
import re
from typing import TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph


class GraphState(TypedDict):
    outputs: dict[str, str]
    context: str
    iteration: int


AGENT_ID = {agent_id!r}
AGENT_NAME = {agent_name!r}
GOAL = {goal!r}
INSTRUCTIONS = {instructions!r}
MAX_CONTEXT_CHARS = {max_context_chars!r}
MAX_OUTPUT_CHARS = {max_output_chars!r}
MAX_SELF_CORRECTION_ITERATIONS = 2

_PLACEHOLDER_RE = re.compile(r"\\[(?:INSERT|YOUR|ENTER|ADD|REPLACE|TODO|FIXME)[^\\]]*\\]|\\bTODO\\b|\\bFIXME\\b", re.IGNORECASE)


def knapsack_select(items: list[tuple[str, int, float]], budget: int) -> list[str]:
    """0/1 knapsack DP: picks the subset of items maximizing total relevance
    score subject to a hard token budget -- the same algorithm
    app.services.cost_ledger.knapsack_select implements."""
    budget = max(0, int(budget))
    n = len(items)
    if n == 0 or budget == 0:
        return []
    dp = [[0.0] * (budget + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        _id, cost, value = items[i - 1]
        for b in range(budget + 1):
            dp[i][b] = dp[i - 1][b]
            if cost <= b:
                dp[i][b] = max(dp[i][b], dp[i - 1][b - cost] + value)
    selected: list[str] = []
    b = budget
    for i in range(n, 0, -1):
        if dp[i][b] != dp[i - 1][b]:
            _id, cost, _value = items[i - 1]
            selected.append(_id)
            b -= cost
    return selected


def verify_output(text: str) -> tuple[bool, list[str]]:
    """A trimmed-down stand-in for app.services.output_verifier.verify:
    empty/short-output and unresolved-placeholder checks, plus a syntax
    check on any fenced Python/JSON code block."""
    issues: list[str] = []
    stripped = text.strip()
    if not stripped:
        return False, ["Output is completely empty."]
    if len(stripped) < 15:
        issues.append("Output is unusually short.")
    if _PLACEHOLDER_RE.search(stripped):
        issues.append("Contains an unresolved placeholder.")
    for block in re.findall(r"```(?:python|py)\\n(.*?)\\n```", stripped, re.DOTALL):
        try:
            _ast.parse(block)
        except SyntaxError as exc:
            issues.append(f"Python code block has a syntax error: {{exc.msg}}")
    for block in re.findall(r"```json\\n(.*?)\\n```", stripped, re.DOTALL):
        try:
            json.loads(block)
        except json.JSONDecodeError as exc:
            issues.append(f"JSON code block is invalid: {{exc.msg}}")
    return len(issues) == 0, issues


def heuristic_complete(prompt: str, context: str) -> str:
    """Zero-dependency stand-in for a real LLM call -- swap this out for
    your own provider to upgrade output quality without changing the
    graph structure below."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\\s+", context) if s.strip()]
    bullets = "\\n".join(f"- {{s}}" for s in sentences[:5]) or "- No supporting context was available."
    return f"{{prompt.strip()}}\\n{{bullets}}"
'''


def _agent_node_functions() -> list[str]:
    lines = [
        "",
        "_response_cache: dict[str, str] = {}",
        "",
        "",
        "async def budget_gate(state: GraphState) -> GraphState:",
        "    # See app.services.team_budget.is_exceeded -- omitted here since a",
        "    # standalone export has no shared team budget ledger to check against.",
        "    return state",
        "",
        "",
        "async def context_retrieval(state: GraphState) -> GraphState:",
        '    retrieved = [s.strip() for s in re.split(r"(?<=[.!?])\\s+", state["context"]) if s.strip()]',
        '    items = [(str(i), max(1, len(c) // 4), float(len(retrieved) - i)) for i, c in enumerate(retrieved)]',
        "    token_budget = MAX_CONTEXT_CHARS // 4",
        "    selected = set(knapsack_select(items, budget=token_budget))",
        '    packed = "\\n".join(c for i, c in enumerate(retrieved) if str(i) in selected)',
        '    return {**state, "context": packed or state["context"]}',
        "",
        "",
        "async def context_sanitization(state: GraphState) -> GraphState:",
        '    clamped = state["context"][:MAX_CONTEXT_CHARS]',
        '    return {**state, "context": clamped}',
        "",
        "",
        "async def tool_resolution(state: GraphState) -> GraphState:",
        "    # This agent's allowed_tools (see agent_harness.build_harness) --",
        "    # a standalone export has no live tool registry to call into, so",
        "    # this step is a structural no-op here.",
        "    return state",
        "",
        "",
        "async def skill_activation(state: GraphState) -> GraphState:",
        "    # See app.services.skill_engine.activate_skills_for_task -- no",
        "    # registered skills exist in a standalone export.",
        "    return state",
        "",
        "",
        "async def learning_retrieval(state: GraphState) -> GraphState:",
        "    # See app.services.learning.corrections_for -- no learning ledger",
        "    # exists in a standalone export.",
        "    return state",
        "",
        "",
        "async def prompt_synthesis(state: GraphState) -> GraphState:",
        '    prompt = f"[{AGENT_NAME}] Goal: {GOAL}\\nInstructions: {INSTRUCTIONS}"',
        '    return {**state, "outputs": {**state["outputs"], "_prompt": prompt}}',
        "",
        "",
        "async def model_inference(state: GraphState) -> GraphState:",
        '    prompt = state["outputs"].get("_prompt", GOAL)',
        '    cache_key = hashlib.sha256((prompt + state["context"]).encode()).hexdigest()',
        "    if cache_key in _response_cache:",
        "        output = _response_cache[cache_key]",
        "    else:",
        '        output = heuristic_complete(prompt, state["context"])',
        "        _response_cache[cache_key] = output",
        '    return {**state, "outputs": {**state["outputs"], "_latest": output}}',
        "",
        "",
        "async def output_verification(state: GraphState) -> str:",
        '    is_valid, _issues = verify_output(state["outputs"].get("_latest", ""))',
        '    if is_valid or state["iteration"] >= MAX_SELF_CORRECTION_ITERATIONS:',
        '        return "state_emit"',
        '    return "model_inference"',
        "",
        "",
        "async def bump_iteration(state: GraphState) -> GraphState:",
        '    return {**state, "iteration": state["iteration"] + 1}',
        "",
        "",
        "async def state_emit(state: GraphState) -> GraphState:",
        '    output = state["outputs"].get("_latest", "")[:MAX_OUTPUT_CHARS]',
        '    return {**state, "outputs": {**state["outputs"], AGENT_ID: output, "_latest": output}}',
        "",
        "",
    ]
    return lines


def _human_review_node_functions() -> list[str]:
    return [
        "",
        "async def pass_through(state: GraphState) -> GraphState:",
        '    output = state["outputs"].get("_latest", "")',
        '    return {**state, "outputs": {**state["outputs"], AGENT_ID: output}}',
        "",
        "",
        "async def state_emit(state: GraphState) -> GraphState:",
        "    return state",
        "",
        "",
    ]


def generate_agent_langgraph_code(
    agent: AgentDefinition, role: BusinessRoleSchema | None = None, team_id: str | None = None,
    filename: str = "agent_workflow.py",
) -> str:
    """Standalone, runnable Python implementing this one agent's internal
    state machine as a real langgraph.graph.StateGraph.

    `role`/`team_id` aren't read here -- the export is deliberately self-
    contained with no backend/team dependency -- but kept in the signature
    to mirror build_agent_state_graph's, so callers (e.g. state_graph_
    router) don't need to special-case which function accepts what."""
    header = _CODE_HEADER.format(
        safe_name=_comment_safe(agent.name), archetype=agent.archetype.value, filename=filename,
        agent_id=agent.id, agent_name=agent.name, goal=agent.goal, instructions=agent.instructions,
        max_context_chars=agent_harness.build_harness(agent.id, agent.archetype, "demo").max_context_chars,
        max_output_chars=agent_harness.build_harness(agent.id, agent.archetype, "demo").max_output_chars,
    )
    lines = [header]

    if agent.archetype == AgentArchetype.HUMAN_REVIEW:
        lines.extend(_human_review_node_functions())
        node_names = ["pass_through", "state_emit"]
        lines.append("def build_graph():")
        lines.append("    graph = StateGraph(GraphState)")
        for name in node_names:
            lines.append(f"    graph.add_node({name!r}, {name})")
        lines.append(f"    graph.add_edge(START, {node_names[0]!r})")
        for prev, nxt in itertools.pairwise(node_names):
            lines.append(f"    graph.add_edge({prev!r}, {nxt!r})")
        lines.append(f"    graph.add_edge({node_names[-1]!r}, END)")
        lines.append("    return graph.compile(checkpointer=MemorySaver())")
    else:
        lines.extend(_agent_node_functions())
        straight_line = [
            "budget_gate", "context_retrieval", "context_sanitization", "tool_resolution",
            "skill_activation", "learning_retrieval", "prompt_synthesis", "model_inference",
        ]
        lines.append("def build_graph():")
        lines.append("    graph = StateGraph(GraphState)")
        for name in straight_line:
            lines.append(f"    graph.add_node({name!r}, {name})")
        lines.append('    graph.add_node("bump_iteration", bump_iteration)')
        lines.append('    graph.add_node("state_emit", state_emit)')
        lines.append(f"    graph.add_edge(START, {straight_line[0]!r})")
        for prev, nxt in itertools.pairwise(straight_line):
            lines.append(f"    graph.add_edge({prev!r}, {nxt!r})")
        lines.append(
            '    graph.add_conditional_edges("model_inference", output_verification, '
            '{"state_emit": "state_emit", "model_inference": "bump_iteration"})'
        )
        lines.append('    graph.add_edge("bump_iteration", "model_inference")')
        lines.append('    graph.add_edge("state_emit", END)')
        lines.append("    return graph.compile(checkpointer=MemorySaver())")

    lines.append("")
    lines.append("")
    lines.append("async def main() -> None:")
    lines.append("    compiled = build_graph()")
    lines.append('    config = {"configurable": {"thread_id": "demo-run"}}')
    lines.append(
        '    initial_state: GraphState = {"outputs": {}, '
        '"context": "Replace this with your own seed context.", "iteration": 0}'
    )
    lines.append("    result = await compiled.ainvoke(initial_state, config)")
    lines.append('    print(result["outputs"].get("_latest", ""))')
    lines.append("")
    lines.append("")
    lines.append('if __name__ == "__main__":')
    lines.append("    asyncio.run(main())")
    lines.append("")

    code = "\n".join(lines)
    ast.parse(code)  # fail loud here rather than hand back code that doesn't even parse
    return code


# ---------------------------------------------------------------------------
# Interactive step-by-step simulation -- a dry run through the real state
# graph. Uses real services wherever that's free/safe (memory retrieval,
# knapsack packing, skill activation, learning lookup, output verification
# against a synthesized output) but never calls a billed model provider,
# never writes a trace span, and never broadcasts a real WebSocket event --
# a "view" feature must never have side effects on live run/telemetry data
# or incur real API cost.
# ---------------------------------------------------------------------------

def _resolve_entity(entity_type: str, entity_id: str) -> tuple[AgentDefinition, BusinessRoleSchema, str | None]:
    if entity_type == "archetype":
        archetype = AgentArchetype(entity_id)
        return workforce_generator.build_agent_for_archetype(archetype, _DEMO_ROLE), _DEMO_ROLE, None

    if entity_type == "agent":
        for team in workforce_generator.list_teams():
            for a in team.agents:
                if a.id == entity_id:
                    return a, team.source_role, team.id
        raise ValueError(f"no agent found with id '{entity_id}'")

    raise ValueError(f"unsupported entity_type '{entity_type}' -- expected 'agent' or 'archetype'")


def simulate_state_graph(entity_type: str, entity_id: str, input_payload: dict | None = None) -> dict:
    agent, role, team_id = _resolve_entity(entity_type, entity_id)
    seed_context = (input_payload or {}).get("context", "") or "\n".join(
        role.responsibilities + role.kpis + role.business_rules
    )
    collection = f"team-{team_id}" if team_id else None

    steps: list[dict] = []
    t0 = time.perf_counter()

    def _step(state_id: str, label: str, data: dict, note: str = "") -> None:
        steps.append({
            "state_id": state_id, "label": label,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
            "data": data, "note": note,
        })

    if agent.archetype == AgentArchetype.HUMAN_REVIEW:
        _step("pass_through", "Pass Through Latest Output", {"output": seed_context[:300]})
        _step("state_emit", "Output Clamping & Telemetry Emit", {"output_length": len(seed_context)})
        return {
            "entity_type": entity_type, "entity_id": entity_id, "agent_name": agent.name,
            "archetype": agent.archetype.value, "steps": steps,
            "final_output": seed_context[:agent_harness.build_harness(agent.id, agent.archetype, "sim").max_output_chars],
        }

    harness = agent_harness.build_harness(agent.id, agent.archetype, collection or "sim-demo")
    budget_exceeded = False
    if team_id:
        from app.services import team_budget
        budget_exceeded = team_budget.is_exceeded(team_id)
    _step("budget_gate", "Team Budget Check", {"team_id": team_id, "budget_exceeded": budget_exceeded})

    retrieved: list[str] = []
    if collection:
        from app.services import memory_store
        retrieved = memory_store.query(collection, agent.goal, n_results=6)
    if not retrieved:
        retrieved = [s.strip() for s in seed_context.replace("\n", ". ").split(". ") if s.strip()][:6]
    knapsack_items = [(str(i), cost_ledger.count_tokens(c), float(len(retrieved) - i)) for i, c in enumerate(retrieved)]
    token_budget = harness.max_context_chars // 4
    selected = set(cost_ledger.knapsack_select(knapsack_items, budget=token_budget))
    context = "\n".join(c for i, c in enumerate(retrieved) if str(i) in selected) or seed_context
    _step("context_retrieval", "Context Knapsack Retrieval", {
        "candidates": len(retrieved), "selected": len(selected), "token_budget": token_budget,
    })

    context = sanitize_text(harness.clamp_context(context), max_len=harness.max_context_chars)
    _step("context_sanitization", "Context Sanitization & Clamping", {"context_chars": len(context)})

    tool_note = "no impact_analysis-capable tools granted to this archetype"
    if harness.can_use_tool("impact_analysis") and role.business_rules:
        result = agent_tools.registry.call("impact_analysis", {"label": role.business_rules[0], "kind": "rule"}, harness)
        tool_note = f"impact_analysis: ok={result.ok}, {len(result.output or [])} related node(s)" if result.ok else result.error
    _step("tool_resolution", "Tool Resolution & Impact Analysis", {"allowed_tools": list(harness.allowed_tools)}, note=tool_note)

    activations = skill_engine.activate_skills_for_task(agent.archetype.value, agent.goal, context)
    _step("skill_activation", "Skill Progressive Disclosure", {
        "active_skills": [a.skill_name for a in activations],
    })

    corrections = learning.corrections_for(agent.archetype.value, role.industry, context=context)
    _step("learning_retrieval", "Past Corrections Retrieval", {
        "corrections_applied": [c.guideline or c.trigger_rule for c in corrections],
    })

    prompt = f"[{agent.name}] Goal: {agent.goal}\nInstructions: {agent.instructions}"
    _step("prompt_synthesis", "Prompt Assembly", {"prompt_chars": len(prompt)})

    from app.core import config as _config
    if _config.LLM_PROVIDER in ("heuristic", "ollama"):
        from app.services.llm_provider import get_provider_chain
        output = get_provider_chain().complete(prompt, wrap_as_context(context))
        inference_note = f"real inference via configured free/local provider '{_config.LLM_PROVIDER}'"
    else:
        output = f"[SIMULATED -- no real call made to billed provider '{_config.LLM_PROVIDER}']\n{prompt}"
        inference_note = f"skipped a real call to billed provider '{_config.LLM_PROVIDER}'; showing a placeholder instead"
    _step("model_inference", "Cached Model Inference", {"output_chars": len(output)}, note=inference_note)

    verification = output_verifier.verify(output, agent.archetype.value)
    _step("output_verification", "Output Verification & Bounded Self-Correction", verification.to_dict(), note=(
        "would retry model_inference (up to 2x)" if not verification.is_valid else "passed -- no retry needed"
    ))

    output = harness.clamp_output(output)
    _step("state_emit", "Output Clamping & Telemetry Emit", {"final_output_chars": len(output)})

    return {
        "entity_type": entity_type, "entity_id": entity_id, "agent_name": agent.name,
        "archetype": agent.archetype.value, "steps": steps, "final_output": output,
    }
