"""LangGraph-powered Workflow Intelligence Engine.

Builds a stateful multi-agent execution graph per workforce team, with an
explicit interrupt checkpoint before any agent flagged
`requires_human_approval` (the Human Review Agent). Execution pauses there
until a human approves, modifies, or rejects via the Governance Layer,
then the graph resumes from its persisted checkpoint.
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.core import db as _db
from app.core.sanitize import sanitize_text, wrap_as_context
from app.core.utils import now_iso as _now
from app.core.schemas import (
    AgentDefinition,
    GovernanceDecision,
    RunStatus,
    StepResult,
    StepStatus,
    WorkflowRun,
    WorkforceTeam,
)
from app.services import governance, integrations, learning, memory_store, workforce_generator
from app.services.llm_provider import get_provider
from app.services.ws_manager import manager


class GraphState(TypedDict):
    run_id: str
    outputs: dict[str, str]
    context: str


_provider = get_provider()
_checkpointer = MemorySaver()

_DOC_TABLE = "workflow_runs"

_runs: dict[str, WorkflowRun] = {}
# run_id -> team snapshot at run time. Deliberate, not redundant with
# workforce_generator's team_id -> team registry: this is what each node
# closure and _sync_after_step actually read during execution, so a run
# keeps using the team as it was when the run started even if the source
# team is edited later, and it avoids a DB round-trip per agent step.
_teams: dict[str, WorkforceTeam] = {}
_compiled: dict[str, Any] = {}
_configs: dict[str, dict] = {}


def _load_runs() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            run = WorkflowRun.model_validate(raw)
        except Exception:
            continue
        _runs[run.id] = run
        team = workforce_generator.get_team(run.team_id)
        if team:
            _teams[run.id] = team
        # No entry in _compiled/_configs -- the LangGraph checkpoint itself lived only in
        # process memory, so a run that was mid-flight at shutdown can't be resumed.
        # Settle it into a terminal state now rather than leaving it stuck forever as
        # "awaiting approval" with no way to ever approve it.
        if run.status in (RunStatus.RUNNING, RunStatus.PAUSED_FOR_APPROVAL):
            run.status = RunStatus.ERROR
            run.final_report = (
                "Workflow interrupted by a server restart before it could complete. "
                "This run cannot be resumed -- start a new one."
            )
            run.updated_at = _now()
            for step in run.steps:
                if step.status in (StepStatus.RUNNING, StepStatus.AWAITING_APPROVAL, StepStatus.PENDING):
                    step.status = StepStatus.ERROR
            _persist_run(run)

            for pending_req in governance.list_pending():
                if pending_req.run_id == run.id:
                    governance.decide(
                        pending_req.id,
                        GovernanceDecision.REJECT,
                        reviewer="system",
                        notes="Auto-resolved: orphaned by a server restart before it could be reviewed.",
                    )


def _persist_run(run: WorkflowRun) -> None:
    _db.doc_upsert(_DOC_TABLE, run.id, run.model_dump(), created_at=run.created_at)


_load_runs()


def get_run(run_id: str) -> WorkflowRun | None:
    return _runs.get(run_id)


def list_runs() -> list[WorkflowRun]:
    return sorted(_runs.values(), key=lambda r: r.created_at, reverse=True)


def is_resumable(run_id: str) -> bool:
    return run_id in _compiled


def _step_for(run: WorkflowRun, agent_id: str) -> StepResult:
    return next(s for s in run.steps if s.agent_id == agent_id)


def _make_node(agent: AgentDefinition, collection_name: str, run_id: str, industry: str):
    async def node(state: GraphState) -> GraphState:
        run = _runs[run_id]
        step = _step_for(run, agent.id)
        step.status = StepStatus.RUNNING
        step.started_at = _now()
        await manager.broadcast(
            run_id, {"type": "step_started", "agent_id": agent.id, "agent_name": agent.name}
        )

        if agent.archetype.value == "human_review":
            output = state["outputs"].get("_latest", "")
        else:
            retrieved = memory_store.query(collection_name, agent.goal, n_results=3)
            context = "\n".join(retrieved) or state["context"]
            # Uploaded documents and stored memory are untrusted input from the
            # LLM's perspective -- sanitize before it ever reaches a prompt.
            context = sanitize_text(context, max_len=4000)

            past_corrections = learning.corrections_for(agent.archetype.value, industry)
            if past_corrections:
                # Front-loaded: even the crude heuristic provider (which just takes the
                # first few sentences of context) will surface these; a real LLM would
                # weigh them regardless of position, but leading with them is still best practice.
                # corrections_for() results are already sanitized at write time (see
                # learning.record_correction), so no second pass needed here.
                examples = "\n".join(
                    f"- A past output was corrected to: {c.corrected_output[:200]}" for c in past_corrections
                )
                context = f"Apply lessons from past human corrections:\n{examples}\n\n{context}"

            prompt = f"[{agent.name}] Goal: {agent.goal}\nInstructions: {agent.instructions}"
            output = _provider.complete(prompt, wrap_as_context(context))

        step.output = output
        step.status = StepStatus.COMPLETE
        step.finished_at = _now()
        run.updated_at = _now()
        await manager.broadcast(
            run_id,
            {"type": "step_finished", "agent_id": agent.id, "agent_name": agent.name, "output": output},
        )

        return {**state, "outputs": {**state["outputs"], agent.id: output, "_latest": output}}

    return node


def _build_graph(team: WorkforceTeam, run_id: str):
    graph = StateGraph(GraphState)
    ordered = sorted(team.agents, key=lambda a: a.order)
    collection_name = f"team-{team.id}"

    for agent in ordered:
        graph.add_node(agent.id, _make_node(agent, collection_name, run_id, team.source_role.industry))

    graph.add_edge(START, ordered[0].id)
    for prev, nxt in zip(ordered, ordered[1:]):
        graph.add_edge(prev.id, nxt.id)
    graph.add_edge(ordered[-1].id, END)

    interrupt_before = [a.id for a in ordered if a.requires_human_approval]
    return graph.compile(checkpointer=_checkpointer, interrupt_before=interrupt_before)


async def start_run(team: WorkforceTeam, seed_context: str = "") -> WorkflowRun:
    ordered = sorted(team.agents, key=lambda a: a.order)
    run = WorkflowRun(
        team_id=team.id,
        team_name=team.name,
        steps=[
            StepResult(agent_id=a.id, agent_name=a.name, archetype=a.archetype, order=a.order)
            for a in ordered
        ],
    )
    _runs[run.id] = run
    _teams[run.id] = team

    if seed_context:
        memory_store.add_document(f"team-{team.id}", doc_id=f"seed-{run.id}", text=seed_context)

    compiled = _build_graph(team, run.id)
    _compiled[run.id] = compiled
    config = {"configurable": {"thread_id": run.id}}
    _configs[run.id] = config

    initial_state: GraphState = {"run_id": run.id, "outputs": {}, "context": seed_context}
    await compiled.ainvoke(initial_state, config)
    await _sync_after_step(run, compiled, config)
    return run


async def _sync_after_step(run: WorkflowRun, compiled, config) -> None:
    state = await compiled.aget_state(config)
    if state.next:
        next_agent_id = state.next[0]
        team = _teams[run.id]
        agent = next(a for a in team.agents if a.id == next_agent_id)
        step = _step_for(run, agent.id)
        step.status = StepStatus.AWAITING_APPROVAL
        run.status = RunStatus.PAUSED_FOR_APPROVAL
        run.updated_at = _now()

        ordered = sorted(team.agents, key=lambda a: a.order)
        agent_index = ordered.index(agent)
        producer_archetype = ordered[agent_index - 1].archetype.value if agent_index > 0 else ""

        recommendation = state.values["outputs"].get("_latest", "")
        req = governance.create_request(run.id, agent.id, agent.name, recommendation, producer_archetype)
        await manager.broadcast(
            run.id,
            {
                "type": "awaiting_approval",
                "agent_id": agent.id,
                "agent_name": agent.name,
                "request_id": req.id,
                "recommendation": recommendation,
            },
        )
    else:
        run.status = RunStatus.COMPLETE
        run.final_report = state.values["outputs"].get("_latest", "")
        run.updated_at = _now()
        await manager.broadcast(run.id, {"type": "run_complete", "final_report": run.final_report})

        team = _teams[run.id]
        if team.integrations:
            results = integrations.execute_for_run(run, team)
            await manager.broadcast(
                run.id,
                {
                    "type": "integrations_executed",
                    "results": [r.model_dump() for r in results],
                },
            )

    _persist_run(run)


async def resume_after_decision(
    run_id: str, decision: GovernanceDecision, modified_output: str | None
) -> WorkflowRun:
    run = _runs[run_id]
    compiled = _compiled[run_id]
    config = _configs[run_id]

    state = await compiled.aget_state(config)
    agent_id = state.next[0]
    step = _step_for(run, agent_id)

    if decision == GovernanceDecision.REJECT:
        step.status = StepStatus.REJECTED
        run.status = RunStatus.ERROR
        run.final_report = "Workflow halted: human reviewer rejected the recommendation."
        run.updated_at = _now()
        await manager.broadcast(run.id, {"type": "run_rejected", "agent_id": agent_id})
        _persist_run(run)
        return run

    if decision == GovernanceDecision.MODIFY and modified_output is not None:
        outputs = {**state.values["outputs"], "_latest": modified_output}
        await compiled.aupdate_state(config, {"outputs": outputs})
        step.status = StepStatus.MODIFIED
    else:
        step.status = StepStatus.APPROVED

    run.status = RunStatus.RUNNING
    await manager.broadcast(run.id, {"type": "step_approved", "agent_id": agent_id, "decision": decision.value})

    await compiled.ainvoke(None, config)
    await _sync_after_step(run, compiled, config)
    return run
