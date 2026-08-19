"""Deterministic compiler: turns a validated WorkflowGraphDSL into

  1. a real, live-executable `langgraph.graph.StateGraph` (compile_live_graph,
     run_dsl/resume_dsl -- used by dsl_router's /run and /resume endpoints,
     the Studio's actual "run this workflow" button, not a simulation),
  2. standalone runnable Python source (generate_standalone_code -- same
     repr()-safe embedding + ast.parse() self-check pattern as
     app.services.langgraph_code_generator, extended to also emit real
     conditional-edge routing functions, which that module's fixed-line
     pipelines never needed),
  3. a deployable ZIP bundle (build_zip -- adapted from
     app.services.workflow_zip_exporter's app.py/index.html templates to a
     graph shape that can branch/loop, not just march node-to-node), and
  4. a WorkforceTeam adapter (to_workforce_team) for callers that want to
     run a DSL through Oorigoo's existing linear execution/governance/
     integration pipeline instead.

── Real execution, not a mock ──────────────────────────────────────────
Node functions call the real provider chain (app.services.llm_provider,
defaulting to the free zero-dependency heuristic provider), the real tool
registry (app.services.agent_tools), and -- for `react_agent` nodes -- the
same production multi-turn ReAct loop every agents/<archetype>/base_agent.py
subclasses (app.services.react_core.BaseReActAgent), not a simplified
stand-in. A DSL node's one declared `tool` becomes that ReAct agent's one
allowed tool for that step.

── Honest scope limit ──────────────────────────────────────────────────
to_workforce_team() linearizes the DSL (see _linear_order: a topological
sort of the direct-edge graph, with non-cycle-creating conditional edges
folded in as ordering hints so a checkpoint reached only via a branch
still lands in a sensible position) into WorkforceTeam's fixed-order
AgentDefinition list -- true parallel/conditional *branching* itself has
no equivalent in app.services.workflow_engine's linear pipeline model, so
a WorkforceTeam run always executes every node in that one fixed order,
never actually branching or running two nodes concurrently. Human-review
gating survives (requires_human_approval carries over). Real branching/
looping/parallel *execution* only exists via compile_live_graph() and the
standalone code/ZIP export -- never claim a WorkforceTeam run retains
conditional DSL topology.
─────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import ast
import io
import json
import re
import zipfile
from typing import Annotated, Any, TypedDict

from app.core.schemas import (
    AgentArchetype,
    AgentDefinition,
    ArchitectureStatus,
    BusinessRoleSchema,
    DSLConditionalEdge,
    DSLNode,
    WorkflowGraphDSL,
    WorkforceTeam,
)
from app.services import agent_tools, diagram_layout, graph_algorithms, llm_provider
from app.services.agent_harness import AgentHarness
from app.services.react_core import BaseReActAgent, ReActConfig

START = "__start__"
END = "__end__"

_OPERATORS = {
    "gte": lambda v, t: v is not None and float(v) >= t,
    "lte": lambda v, t: v is not None and float(v) <= t,
    "gt": lambda v, t: v is not None and float(v) > t,
    "lt": lambda v, t: v is not None and float(v) < t,
    "eq": lambda v, t: v == t,
    "truthy": lambda v, _t: bool(v),
    "falsy": lambda v, _t: not v,
}


def _comment_safe(text: str, max_len: int = 160) -> str:
    return " ".join(text.split())[:max_len]


def _slug(text: str) -> str:
    slugged = re.sub(r"[^a-zA-Z0-9_]", "_", text)
    return slugged if slugged and not slugged[0].isdigit() else f"n_{slugged}"


# ---------------------------------------------------------------------------
# 1. Live executable StateGraph
# ---------------------------------------------------------------------------

def _context_from_state(state: dict, input_keys: list[str]) -> str:
    lines = [f"{k}: {state[k]}" for k in input_keys if state.get(k) not in (None, "", [])]
    if not lines:
        lines = [f"{k}: {v}" for k, v in state.items() if k not in ("_trace", "_latest") and v not in (None, "", [])]
    return "\n".join(lines)


_TRACE_PREFIX = "_trace__"


def _trace_entry(node: DSLNode, output: str) -> dict:
    """Each node writes its trace entry under its own uniquely-named state
    key (`_trace__<node_id>`) rather than appending to one shared `_trace`
    list -- under the merge-reducer schema (see _merge_state), two nodes
    that ran in the same superstep (a real parallel fan-out) would each
    read the *same* prior list and return conflicting full-list replacements,
    silently dropping one branch's entry. Unique per-node keys never
    collide, by construction. _state_response() reassembles the ordered
    trace from these using the DSL's own node order."""
    return {f"{_TRACE_PREFIX}{node.id}": {"node_id": node.id, "label": node.name, "output": output[:500]}}


def _harness_for(node: DSLNode, dsl_id: str) -> AgentHarness:
    allowed = (node.tool,) if node.tool else ()
    return AgentHarness(agent_id=node.id, archetype=AgentArchetype.SPECIALIST, memory_collection=f"dsl-{dsl_id}", allowed_tools=allowed)


_NUMBER_RE = re.compile(r"-?\d+\.?\d*")


def _coerce_output_value(raw_text: str, declared_type: str) -> Any:
    """A node's real output is always free text (an LLM/tool/ReAct result),
    but a declared output_key may be typed "number" or "boolean" in
    state_schema (e.g. confidence_score, consumed by a conditional edge's
    numeric comparison) -- coerce best-effort instead of handing a
    conditional edge a raw sentence and crashing on float(sentence)."""
    if declared_type == "number":
        match = _NUMBER_RE.search(raw_text)
        return float(match.group()) if match else 0.5
    if declared_type == "boolean":
        lowered = raw_text.lower()
        return any(w in lowered for w in ("true", "yes", "approved", "confirmed", "pass"))
    return raw_text


def _output_update(node: DSLNode, output: str, state_schema: dict) -> dict[str, Any]:
    return {key: _coerce_output_value(output, state_schema.get(key, "string")) for key in node.output_keys}


def _llm_node_fn(node: DSLNode, state_schema: dict):
    async def _fn(state: DSLGraphState) -> dict:
        context = _context_from_state(state["data"], node.input_keys)
        output = llm_provider.get_provider_chain().complete(node.prompt or node.name, context)
        update = _output_update(node, output, state_schema)
        update["_latest"] = output
        update.update(_trace_entry(node, output))
        return {"data": update}
    return _fn


def _tool_node_fn(node: DSLNode, dsl_id: str, state_schema: dict):
    harness = _harness_for(node, dsl_id)
    agent = BaseReActAgent(node.id, node.name, "dsl", ReActConfig(max_iterations=1, allowed_tool_names=(node.tool,)))

    async def _fn(state: DSLGraphState) -> dict:
        query_text = _context_from_state(state["data"], node.input_keys) or node.prompt or node.name
        args = agent.build_tool_args(node.tool, query_text, harness)
        result = agent_tools.registry.call(node.tool, args, harness)
        output = str(result.output) if result.ok else f"[tool error: {result.error}]"
        update = _output_update(node, output, state_schema)
        update["_latest"] = output
        update.update(_trace_entry(node, output))
        return {"data": update}
    return _fn


def _react_agent_node_fn(node: DSLNode, dsl_id: str, state_schema: dict):
    allowed = (node.tool,) if node.tool else ()
    harness = _harness_for(node, dsl_id)
    agent = BaseReActAgent(node.id, node.name, "dsl", ReActConfig(max_iterations=3, allowed_tool_names=allowed))
    provider = llm_provider.get_provider_chain()

    async def _fn(state: DSLGraphState) -> dict:
        context = _context_from_state(state["data"], node.input_keys)
        result = agent.run(
            goal=node.prompt or node.name, instructions=node.prompt or node.name, context=context,
            harness=harness, provider_complete=lambda p, c: provider.complete(p, c),
        )
        update = _output_update(node, result.output, state_schema)
        update["_latest"] = result.output
        update.update(_trace_entry(node, result.output))
        return {"data": update}
    return _fn


def _human_review_node_fn(node: DSLNode, state_schema: dict):
    async def _fn(state: DSLGraphState) -> dict:
        output = state["data"].get("_latest", "")
        update = _output_update(node, output, state_schema)
        update.update(_trace_entry(node, output))
        return {"data": update}
    return _fn


def _node_fn(node: DSLNode, dsl_id: str, state_schema: dict):
    if node.type.value == "tool":
        return _tool_node_fn(node, dsl_id, state_schema)
    if node.type.value == "react_agent":
        return _react_agent_node_fn(node, dsl_id, state_schema)
    if node.type.value == "human_review":
        return _human_review_node_fn(node, state_schema)
    return _llm_node_fn(node, state_schema)


def _route_fn(ce: DSLConditionalEdge):
    """Returns the *outcome key* ("true"/"false"), which the caller's
    path_map (built from ce.routes) then resolves to an actual target --
    LangGraph's add_conditional_edges(source, path_fn, path_map) requires
    path_fn's return value to be a key in path_map, not the target itself."""
    op = _OPERATORS[ce.operator]
    fallback = next(iter(ce.routes), "false")

    def _route(state: DSLGraphState) -> str:
        value = state["data"].get(ce.condition_key)
        outcome = "true" if op(value, ce.threshold) else "false"
        return outcome if outcome in ce.routes else fallback
    return _route


def _merge_state(left: dict, right: dict) -> dict:
    """Two parallel branches (a real fan-out, e.g. the DevOps template's
    diagnose_logs/diagnose_metrics) finishing in the same superstep both
    write to the "data" channel -- Annotated[dict, _merge_state] makes it a
    proper reducer channel instead of erroring on concurrent writes:
    concurrent partial updates are merged (right's keys win on overlap,
    which never actually happens here since each node only ever returns
    its own declared output_keys plus _latest/_trace)."""
    return {**left, **right}


class DSLGraphState(TypedDict):
    """The graph's top-level schema MUST be a real class -- `issubclass()`
    is called on it internally by langgraph.graph.state.attach_node(), and
    `Annotated[dict, reducer]` alone is a generic-alias object, not a
    class, which made attach_node's `issubclass(input_schema, dict)` check
    fail with `TypeError: issubclass() arg 1 must be a class` under some
    (never fully pinned down -- reproduced only after a prior real,
    failing LLM-provider call earlier in the same process; some interaction
    with the openai SDK's own typing/pydantic machinery is suspected but
    unconfirmed) process states. Wrapping the actual DSL state dict inside
    one field of a real TypedDict class, with the reducer on that field
    instead of the whole schema, sidesteps the fragile call entirely --
    the same category of schema every other LangGraph usage in this
    codebase (workflow_engine.py, langgraph_code_generator.py,
    state_graph_engine.py) already uses, all real TypedDict classes, none
    a bare Annotated alias."""
    data: Annotated[dict, _merge_state]


def compile_live_graph(dsl: WorkflowGraphDSL):
    """Builds and compiles a real langgraph.graph.StateGraph from `dsl`.
    The actual DSL state lives at state["data"] (a plain dict -- DSL
    state_schema is author-defined, not a fixed Python type), merged via
    _merge_state so real parallel fan-out/fan-in (see the DevOps Incident
    Response template) works correctly. See DSLGraphState's docstring for
    why it's wrapped in a real TypedDict rather than a bare Annotated dict."""
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.graph import END as LG_END
    from langgraph.graph import START as LG_START
    from langgraph.graph import StateGraph

    graph = StateGraph(DSLGraphState)
    for node in dsl.nodes:
        graph.add_node(node.id, _node_fn(node, dsl.id, dsl.state_schema))

    for edge in dsl.edges:
        graph.add_edge(LG_START if edge.source == START else edge.source, LG_END if edge.target == END else edge.target)
    for edge in dsl.fixed_edges:
        graph.add_edge(LG_START if edge.source == START else edge.source, LG_END if edge.target == END else edge.target)

    for ce in dsl.conditional_edges:
        route_map = {outcome: (LG_END if target == END else target) for outcome, target in ce.routes.items()}
        graph.add_conditional_edges(ce.source, _route_fn(ce), route_map)

    interrupt_before = [n for n in dsl.interrupt_before if n in {node.id for node in dsl.nodes}]
    return graph.compile(checkpointer=MemorySaver(), interrupt_before=interrupt_before)


# In-memory cache of compiled graphs, keyed by (dsl.id, dsl.updated_at) so
# a MemorySaver checkpointer instance survives across a run()/resume() pair
# for the same thread_id, while an edited (re-planned) DSL compiles fresh.
_compiled_cache: dict[tuple[str, str], Any] = {}


def _get_compiled(dsl: WorkflowGraphDSL):
    key = (dsl.id, dsl.updated_at)
    if key not in _compiled_cache:
        _compiled_cache.clear()  # an edit invalidates any prior compiled version of this DSL
        _compiled_cache[key] = compile_live_graph(dsl)
    return _compiled_cache[key]


def _state_response(thread_id: str, state, dsl: WorkflowGraphDSL) -> dict:
    data = state.values.get("data", {})
    trace = [data[f"{_TRACE_PREFIX}{n.id}"] for n in dsl.nodes if f"{_TRACE_PREFIX}{n.id}" in data]
    return {
        "thread_id": thread_id,
        "status": "paused" if state.next else "complete",
        "next": list(state.next),
        "state": {k: v for k, v in data.items() if not k.startswith("_")},
        "trace": trace,
    }


async def run_dsl(dsl: WorkflowGraphDSL, seed_state: dict, thread_id: str) -> dict:
    compiled = _get_compiled(dsl)
    config = {"configurable": {"thread_id": thread_id}}
    await compiled.ainvoke({"data": seed_state}, config)
    state = await compiled.aget_state(config)
    return _state_response(thread_id, state, dsl)


async def resume_dsl(dsl: WorkflowGraphDSL, thread_id: str) -> dict:
    compiled = _get_compiled(dsl)
    config = {"configurable": {"thread_id": thread_id}}
    state = await compiled.aget_state(config)
    if not state.next:
        raise ValueError("This run is not paused -- nothing to resume.")
    await compiled.ainvoke(None, config)
    state = await compiled.aget_state(config)
    return _state_response(thread_id, state, dsl)


# ---------------------------------------------------------------------------
# 2. Standalone Python export
# ---------------------------------------------------------------------------

_STANDALONE_HEADER = '''"""Standalone LangGraph workflow: {safe_name}

Auto-generated by Oorigoo from a WorkflowGraphDSL. Runs fully offline out
of the box (a built-in zero-dependency heuristic responder, no API key
required) -- replace heuristic_complete() with a real LLM call to upgrade
output quality without changing the graph structure below. Supports real
conditional branching, not just a fixed line.

Install once:  pip install langgraph
Run:           python {filename}
"""
from __future__ import annotations

import asyncio
import re
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

STATE_SCHEMA = {state_schema!r}
_NUMBER_RE = re.compile(r"-?\\d+\\.?\\d*")


def merge_state(left: dict, right: dict) -> dict:
    """A bare dict schema is one LastValue channel in LangGraph -- two
    parallel branches finishing in the same superstep would otherwise
    raise InvalidUpdateError. This reducer merges concurrent partial
    updates instead (see build_graph()'s Annotated[dict, merge_state])."""
    return {{**left, **right}}


class GraphState(TypedDict):
    """The graph's top-level schema must be a real class, not a bare
    Annotated[dict, reducer] alias -- langgraph internally calls
    issubclass() on it, which raises TypeError against a non-class generic
    alias. Wrapping the actual state in one field of a real TypedDict,
    with the reducer on that field, sidesteps it."""
    data: Annotated[dict, merge_state]


def heuristic_complete(prompt: str, context: str) -> str:
    """Zero-dependency stand-in for a real LLM call -- swap this out for
    your own provider (OpenAI/Anthropic/Ollama/etc.) to upgrade output
    quality without changing the graph structure below."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\\s+", context) if s.strip()]
    bullets = "\\n".join(f"- {{s}}" for s in sentences[:5]) or "- No supporting context was available."
    return f"{{prompt.strip()}}\\n{{bullets}}"


def coerce_output_value(raw_text: str, key: str) -> Any:
    """A node's real output is always free text, but a declared output key
    may be typed "number"/"boolean" in STATE_SCHEMA (e.g. confidence_score,
    consumed by a conditional edge's numeric comparison) -- coerce
    best-effort instead of handing a conditional edge a raw sentence."""
    declared_type = STATE_SCHEMA.get(key, "string")
    if declared_type == "number":
        match = _NUMBER_RE.search(raw_text)
        return float(match.group()) if match else 0.5
    if declared_type == "boolean":
        lowered = raw_text.lower()
        return any(w in lowered for w in ("true", "yes", "approved", "confirmed", "pass"))
    return raw_text
'''


def _standalone_node_function(node: DSLNode, fn_name: str) -> list[str]:
    lines = [f"async def {fn_name}(state: GraphState) -> dict:", f"    # {_comment_safe(node.name)} ({node.type.value})"]
    if node.type.value == "human_review":
        lines.append('    output = state["data"].get("_latest", "")')
    else:
        prompt = node.prompt or node.name
        lines.append(
            f"    context = '\\n'.join(f'{{k}}: {{state[\"data\"][k]}}' for k in {node.input_keys!r} if state[\"data\"].get(k))"
        )
        lines.append(f"    output = heuristic_complete({prompt!r}, context)")
    output_keys = node.output_keys
    lines.append(f"    update = {{key: coerce_output_value(output, key) for key in {output_keys!r}}}")
    lines.append('    update["_latest"] = output')
    # Return only this node's own partial update to the "data" field, not a
    # full stale copy of state["data"] -- under the merge_state reducer, two
    # parallel branches each returning a full stale snapshot (read before
    # either wrote) would let whichever merges second silently overwrite the
    # other's real output, even though the two never touch the same key.
    lines.append('    return {"data": update}')
    lines.append("")
    lines.append("")
    return lines


def _standalone_route_function(ce: DSLConditionalEdge, fn_name: str) -> list[str]:
    """Returns the *outcome key* ("true"/"false"), matched against the
    path_map passed to graph.add_conditional_edges() in build_graph() --
    not the resolved target itself. See _route_fn's docstring for why."""
    fallback_outcome = next(iter(ce.routes), "false")
    valid_outcomes = list(ce.routes.keys())
    lines = [
        f"def {fn_name}(state: GraphState) -> str:",
        f"    value = state[\"data\"].get({ce.condition_key!r})",
        f"    operator = {ce.operator!r}",
        f"    threshold = {ce.threshold!r}",
        "    if operator == 'truthy':",
        "        outcome = 'true' if value else 'false'",
        "    elif operator == 'falsy':",
        "        outcome = 'true' if not value else 'false'",
        "    elif value is None:",
        "        outcome = 'false'",
        "    elif operator == 'eq':",
        "        outcome = 'true' if value == threshold else 'false'",
        "    else:",
        "        comparisons = {'gte': lambda v, t: v >= t, 'lte': lambda v, t: v <= t, 'gt': lambda v, t: v > t, 'lt': lambda v, t: v < t}",
        "        outcome = 'true' if comparisons[operator](float(value), threshold) else 'false'",
        f"    return outcome if outcome in {valid_outcomes!r} else {fallback_outcome!r}",
        "",
        "",
    ]
    return lines


def generate_standalone_code(dsl: WorkflowGraphDSL, filename: str = "workflow.py") -> str:
    if not dsl.nodes:
        raise ValueError("cannot generate LangGraph code for a workflow with no nodes")

    fn_names = {n.id: f"run_{_slug(n.id)}" for n in dsl.nodes}
    route_fn_names = {i: f"route_{_slug(ce.source)}_{i}" for i, ce in enumerate(dsl.conditional_edges)}

    lines: list[str] = [
        _STANDALONE_HEADER.format(safe_name=_comment_safe(dsl.name), filename=filename, state_schema=dsl.state_schema), "",
    ]
    for node in dsl.nodes:
        lines.extend(_standalone_node_function(node, fn_names[node.id]))
    for i, ce in enumerate(dsl.conditional_edges):
        lines.extend(_standalone_route_function(ce, route_fn_names[i]))

    lines.append("def build_graph():")
    lines.append("    graph = StateGraph(GraphState)")
    for node in dsl.nodes:
        lines.append(f"    graph.add_node({node.id!r}, {fn_names[node.id]})")

    def _lg(node_id: str) -> str:
        return "START" if node_id == START else "END" if node_id == END else repr(node_id)

    for edge in [*dsl.edges, *dsl.fixed_edges]:
        lines.append(f"    graph.add_edge({_lg(edge.source)}, {_lg(edge.target)})")
    for i, ce in enumerate(dsl.conditional_edges):
        route_map = {outcome: ("END" if target == END else target) for outcome, target in ce.routes.items()}
        # route_map values need raw identifiers for END, quoted strings otherwise
        rendered_map = "{" + ", ".join(
            f"{outcome!r}: {'END' if target == 'END' else repr(target)}" for outcome, target in route_map.items()
        ) + "}"
        lines.append(f"    graph.add_conditional_edges({ce.source!r}, {route_fn_names[i]}, {rendered_map})")

    interrupt_ids = [n.id for n in dsl.nodes if n.id in dsl.interrupt_before]
    lines.append(f"    interrupt_before = {interrupt_ids!r}")
    lines.append("    return graph.compile(checkpointer=MemorySaver(), interrupt_before=interrupt_before)")
    lines.append("")
    lines.append("")
    lines.append("async def main() -> None:")
    lines.append("    compiled = build_graph()")
    lines.append('    config = {"configurable": {"thread_id": "demo-run"}}')
    lines.append(f"    initial_state: GraphState = {{\"data\": {dict.fromkeys(dsl.state_schema, '')!r}}}")
    lines.append("    await compiled.ainvoke(initial_state, config)")
    lines.append("    state = await compiled.aget_state(config)")
    lines.append("    if state.next:")
    lines.append(
        '        print(f"Paused before {state.next} for human review. '
        'Call compiled.ainvoke(None, config) again after approval to resume.")'
    )
    lines.append("    else:")
    lines.append('        print(state.values["data"].get("_latest", ""))')
    lines.append("")
    lines.append("")
    lines.append('if __name__ == "__main__":')
    lines.append("    asyncio.run(main())")
    lines.append("")

    code = "\n".join(lines)
    ast.parse(code)  # fail loud here rather than hand back code that doesn't even parse
    return code


# ---------------------------------------------------------------------------
# 3. Deployable ZIP bundle
# ---------------------------------------------------------------------------

_REQUIREMENTS = "langgraph==0.2.62\nfastapi>=0.115\nuvicorn[standard]>=0.32\n"

_APP_PY_TEMPLATE = '''"""Standalone test server for the exported workflow -- a thin FastAPI
wrapper around workflow.py's own build_graph(). No dependency on Oorigoo
itself; this file only ever imports from workflow.py, a sibling in this
same bundle.

Run:  python app.py    then open http://localhost:8000
"""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from workflow import build_graph

app = FastAPI(title={dsl_name!r})
_compiled = build_graph()
_INDEX_HTML = (Path(__file__).parent / "templates" / "index.html").read_text(encoding="utf-8")


class RunRequest(BaseModel):
    seed_state: dict = {{}}


class ResumeRequest(BaseModel):
    thread_id: str


def _state_response(thread_id: str, state) -> dict:
    data = state.values.get("data", {{}})
    return {{
        "thread_id": thread_id,
        "status": "paused" if state.next else "complete",
        "next": list(state.next),
        "state": {{k: v for k, v in data.items() if not k.startswith("_")}},
    }}


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return _INDEX_HTML


@app.post("/api/run")
async def run_workflow(body: RunRequest) -> dict:
    thread_id = uuid.uuid4().hex
    config = {{"configurable": {{"thread_id": thread_id}}}}
    await _compiled.ainvoke({{"data": body.seed_state}}, config)
    state = await _compiled.aget_state(config)
    return _state_response(thread_id, state)


@app.post("/api/resume")
async def resume_workflow(body: ResumeRequest) -> dict:
    config = {{"configurable": {{"thread_id": body.thread_id}}}}
    state = await _compiled.aget_state(config)
    if not state.next:
        raise HTTPException(status_code=409, detail="This run is not paused -- nothing to resume.")
    await _compiled.ainvoke(None, config)
    state = await _compiled.aget_state(config)
    return _state_response(body.thread_id, state)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
'''

_INDEX_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{dsl_name} -- Workflow Test Runner</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 32px; min-height: 100vh; background: #0a0d14; color: #e8eaf0; font-family: -apple-system, "Segoe UI", Inter, sans-serif; }}
  .wrap {{ max-width: 760px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .sub {{ color: #8b91a3; font-size: 13px; margin: 0 0 24px; }}
  .card {{ background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 20px; margin-bottom: 16px; }}
  button {{ background: linear-gradient(135deg, #6f5cff, #4c3ce0); color: white; border: none; border-radius: 8px; padding: 10px 18px; font-weight: 600; font-size: 13px; cursor: pointer; margin-top: 12px; }}
  button:disabled {{ opacity: 0.5; cursor: not-allowed; }}
  button.secondary {{ background: #10131c; border: 1px solid rgba(255,255,255,0.08); }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; }}
  .badge.paused {{ background: rgba(245,165,36,0.15); color: #f5a524; }}
  .badge.complete {{ background: rgba(45,212,191,0.15); color: #2dd4bf; }}
  pre {{ white-space: pre-wrap; font-size: 12.5px; color: #8b91a3; margin: 0; max-height: 220px; overflow-y: auto; }}
  #error {{ color: #f5455c; font-size: 12.5px; margin-top: 8px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>{dsl_name}</h1>
  <p class="sub">Standalone LangGraph workflow test runner -- runs fully offline, supports real conditional branching.</p>
  <div class="card">
    <button id="runBtn" onclick="runWorkflow()">Run Workflow</button>
    <div id="error"></div>
  </div>
  <div class="card" id="statusCard" style="display:none;">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 12px;">
      <strong>Run <span id="threadId"></span></strong>
      <span id="statusBadge" class="badge"></span>
    </div>
    <pre id="stateOut"></pre>
    <button id="resumeBtn" class="secondary" onclick="resumeWorkflow()" style="display:none;">Approve &amp; Continue</button>
  </div>
</div>
<script>
let currentThreadId = null;
function renderState(data) {{
  document.getElementById("statusCard").style.display = "block";
  document.getElementById("threadId").textContent = data.thread_id;
  const badge = document.getElementById("statusBadge");
  badge.className = "badge " + data.status;
  badge.textContent = data.status;
  document.getElementById("stateOut").textContent = JSON.stringify(data.state, null, 2) + (data.status === "paused" ? "\\n\\nPaused before: " + data.next.join(", ") : "");
  document.getElementById("resumeBtn").style.display = data.status === "paused" ? "inline-block" : "none";
}}
async function runWorkflow() {{
  const btn = document.getElementById("runBtn");
  btn.disabled = true;
  document.getElementById("error").textContent = "";
  try {{
    const res = await fetch("/api/run", {{ method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{seed_state: {{}}}}) }});
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    const data = await res.json();
    currentThreadId = data.thread_id;
    renderState(data);
  }} catch (err) {{ document.getElementById("error").textContent = err.message; }} finally {{ btn.disabled = false; }}
}}
async function resumeWorkflow() {{
  if (!currentThreadId) return;
  const btn = document.getElementById("resumeBtn");
  btn.disabled = true;
  document.getElementById("error").textContent = "";
  try {{
    const res = await fetch("/api/resume", {{ method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{thread_id: currentThreadId}}) }});
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    renderState(await res.json());
  }} catch (err) {{ document.getElementById("error").textContent = err.message; }} finally {{ btn.disabled = false; }}
}}
</script>
</body>
</html>
"""

_README_TEMPLATE = """# {dsl_name} -- Standalone Workflow Bundle

Exported by Oorigoo. Zero dependency on Oorigoo itself.

## Contents

- `workflow.py` -- a real, runnable LangGraph `StateGraph` for this workflow,
  including any conditional branches/loops it was designed with. Runs fully
  offline via a built-in heuristic responder; swap it out for a real LLM call
  to upgrade output quality without touching the graph structure.
- `app.py` + `templates/index.html` -- a small local test server + UI.
- `requirements.txt` -- the only third-party packages this bundle needs.

## Run it

```bash
pip install -r requirements.txt
python workflow.py       # one-shot CLI run
python app.py             # interactive test UI at http://localhost:8000
```

## Nodes in this workflow

{node_list}
"""


def _node_list_markdown(dsl: WorkflowGraphDSL) -> str:
    lines = []
    for n in dsl.nodes:
        gate = " *(requires human approval)*" if n.requires_human_approval else ""
        lines.append(f"- **{n.name}** ({n.type.value}){gate}")
    return "\n".join(lines)


def build_zip(dsl: WorkflowGraphDSL) -> bytes:
    workflow_code = generate_standalone_code(dsl, filename="workflow.py")
    ast.parse(workflow_code)

    app_code = _APP_PY_TEMPLATE.format(dsl_name=dsl.name)
    ast.parse(app_code)

    index_html = _INDEX_HTML_TEMPLATE.format(dsl_name=dsl.name.replace("<", "&lt;").replace(">", "&gt;"))
    readme = _README_TEMPLATE.format(dsl_name=dsl.name, node_list=_node_list_markdown(dsl))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("workflow.py", workflow_code)
        archive.writestr("app.py", app_code)
        archive.writestr("templates/index.html", index_html)
        archive.writestr("requirements.txt", _REQUIREMENTS)
        archive.writestr("sample_input.json", json.dumps(dict.fromkeys(dsl.state_schema, ""), indent=2))
        archive.writestr("README.md", readme)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# 4. WorkforceTeam adapter (see module docstring's honest scope-limit note)
# ---------------------------------------------------------------------------

_TYPE_TO_ARCHETYPE = {
    "human_review": AgentArchetype.HUMAN_REVIEW,
    "tool": AgentArchetype.RESEARCH,
    "react_agent": AgentArchetype.SPECIALIST,
    "llm": AgentArchetype.ANALYST,
}


def _linear_order(dsl: WorkflowGraphDSL) -> list[str]:
    """A proper topological sort (respects fan-in: a node with two
    predecessors, e.g. a synthesis step after a real parallel fan-out,
    only comes after *both*) of the direct-edge graph -- guaranteed
    acyclic per dsl_validator -- with conditional edges opportunistically
    folded in as *extra* ordering hints, one at a time, each kept only if
    it doesn't introduce a cycle.

    That last part matters: a node reached *only* via a conditional edge
    (e.g. a human_review checkpoint reached solely from a low-confidence
    branch) has in-degree 0 in the direct-edge-only graph, so a naive
    topological sort on direct edges alone can place it arbitrarily early
    -- folding in its conditional predecessor edge (when doing so doesn't
    create a cycle) anchors it in the right neighborhood instead. A
    genuine conditional loop-back *would* create a cycle, so it's simply
    skipped as an ordering hint -- it still executes as a real loop at
    runtime (see compile_live_graph), just isn't representable in this
    linear WorkforceTeam ordering.
    """
    node_id_set = {n.id for n in dsl.nodes}
    pairs = [(e.source, e.target) for e in [*dsl.edges, *dsl.fixed_edges] if e.source in node_id_set and e.target in node_id_set]

    for ce in dsl.conditional_edges:
        if ce.source not in node_id_set:
            continue
        for target in ce.routes.values():
            if target not in node_id_set:
                continue
            trial = graph_algorithms.build_adjacency(list(node_id_set), [*pairs, (ce.source, target)])
            if not graph_algorithms.has_cycle(trial):
                pairs.append((ce.source, target))

    adj = graph_algorithms.build_adjacency(list(node_id_set), pairs)
    order = graph_algorithms.topological_sort(adj)
    # Unreachable given the incremental acyclic construction above, but an
    # ordering helper must never itself crash workforce linearization.
    return order if order is not None else sorted(node_id_set)


def to_workforce_team(dsl: WorkflowGraphDSL, source_role: BusinessRoleSchema | None = None) -> WorkforceTeam:
    """Linearizes the DSL into a fixed-order WorkforceTeam roster (see
    _linear_order). Conditional *branching* itself is not representable in
    that linear model and is dropped here by design -- see module
    docstring -- but conditional edges still inform node *position*."""
    order = _linear_order(dsl)

    role = source_role or BusinessRoleSchema(role_title=dsl.name, industry=dsl.industry, responsibilities=[dsl.description] if dsl.description else [])
    by_id = {n.id: n for n in dsl.nodes}

    agents: list[AgentDefinition] = []
    for i, node_id in enumerate(order):
        node = by_id.get(node_id)
        if node is None:
            continue
        agents.append(AgentDefinition(
            name=node.name,
            archetype=_TYPE_TO_ARCHETYPE.get(node.type.value, AgentArchetype.SPECIALIST),
            goal=node.prompt or node.name,
            instructions=node.prompt or node.name,
            order=i,
            requires_human_approval=node.requires_human_approval or node.type.value == "human_review",
            rationale=f"Linearized from DSL node '{node.id}' ({node.type.value}) in workflow '{dsl.name}'.",
        ))

    return WorkforceTeam(
        name=dsl.name, source_role=role, agents=agents,
        role_research_summary=dsl.description, architecture_status=ArchitectureStatus.PENDING_APPROVAL,
    )


# ---------------------------------------------------------------------------
# State-graph view for the frontend canvas -- reuses the same node/edge
# shape (id/label/category/x/y, source/target/relation/kind) as
# app.services.state_graph_engine, so the Studio can reuse the existing
# StateGraphCanvas.jsx component rather than a bespoke renderer.
# ---------------------------------------------------------------------------

def to_state_graph_view(dsl: WorkflowGraphDSL) -> dict:
    nodes = [{"id": START, "label": "START", "category": "control", "requires_human_approval": False}]
    for n in dsl.nodes:
        nodes.append({
            "id": n.id, "label": n.name, "category": n.type.value,
            "requires_human_approval": n.requires_human_approval, "description": n.prompt,
        })
    nodes.append({"id": END, "label": "END", "category": "control", "requires_human_approval": False})

    edges = []
    for e in [*dsl.edges, *dsl.fixed_edges]:
        edges.append({"source": e.source, "target": e.target, "relation": "", "kind": "sequential"})
    for ce in dsl.conditional_edges:
        for outcome, target in ce.routes.items():
            edges.append({
                "source": ce.source, "target": target,
                "relation": f"{ce.condition_key} {ce.operator} {ce.threshold} = {outcome}", "kind": "conditional",
            })

    node_ids = [n["id"] for n in nodes]
    edge_pairs = [(e["source"], e["target"]) for e in edges]
    positions = diagram_layout.sugiyama_layout(node_ids, edge_pairs)
    for n in nodes:
        x, y = positions.get(n["id"], (0.0, 0.0))
        n["x"], n["y"] = x, y

    return {"dsl_id": dsl.id, "dsl_name": dsl.name, "nodes": nodes, "edges": edges, "interrupt_before": dsl.interrupt_before}
