"""LangGraph-powered Workflow Intelligence Engine.

Builds a stateful multi-agent execution graph per workforce team, with an
explicit interrupt checkpoint before any agent flagged
`requires_human_approval` (the Human Review Agent). Execution pauses there
until a human approves, modifies, or rejects via the Governance Layer,
then the graph resumes from its persisted checkpoint.
"""
from __future__ import annotations

import asyncio
import itertools
from typing import TypedDict

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph

from app.core import config
from app.core import db as _db
from app.core.sanitize import sanitize_text, wrap_as_context
from app.core.schemas import (
    AgentDefinition,
    GovernanceDecision,
    RunStatus,
    StepResult,
    StepStatus,
    WorkflowRun,
    WorkforceTeam,
)
from app.core.utils import now_iso as _now
from app.services import (
    agent_harness,
    agent_loader,
    agent_tools,
    cost_ledger,
    governance,
    integrations,
    learning,
    memory_store,
    output_verifier,
    permissions,
    skill_engine,
    team_budget,
    tracing,
    workforce_generator,
)
from app.services.content_cache import ContentAddressedCache
from app.services.llm_provider import get_provider_chain
from app.services.ws_manager import manager


class GraphState(TypedDict):
    run_id: str
    outputs: dict[str, str]
    context: str


_provider = get_provider_chain()

# AsyncSqliteSaver instead of MemorySaver: checkpoints now survive a process
# restart. It can't be constructed at plain module-import time -- it binds
# internal asyncio primitives (a Lock) to whichever event loop is running
# at construction, and no loop exists yet at import time -- so it's built
# lazily, on first use, by _get_checkpointer() below.
_checkpoint_path = str(config.DATA_DIR / "checkpoints.db")
_checkpointer: AsyncSqliteSaver | None = None
_checkpointer_loop: asyncio.AbstractEventLoop | None = None


async def _get_checkpointer() -> AsyncSqliteSaver:
    """Rebuilds the checkpointer if the running event loop has changed
    since it was last built. In production there is exactly one loop for
    the process's lifetime, so this only ever runs once; it also makes the
    module correct under test runners that give each test its own loop,
    where a loop-bound singleton would otherwise fail with "bound to a
    different event loop" on the second test.
    """
    global _checkpointer, _checkpointer_loop
    current_loop = asyncio.get_running_loop()
    if _checkpointer is None or _checkpointer_loop is not current_loop:
        conn = await aiosqlite.connect(_checkpoint_path)
        _checkpointer = AsyncSqliteSaver(conn)
        await _checkpointer.setup()
        _checkpointer_loop = current_loop
    return _checkpointer

# Content-addressed cache: an agent step with the exact same archetype +
# prompt + retrieved context as one already executed returns instantly
# instead of re-invoking the LLM provider.
_response_cache = ContentAddressedCache(max_size=512)

_DOC_TABLE = "workflow_runs"

_runs: dict[str, WorkflowRun] = {}
# run_id -> team snapshot at run time. Deliberate, not redundant with
# workforce_generator's team_id -> team registry: this is what each node
# closure and _sync_after_step actually read during execution, so a run
# keeps using the team as it was when the run started even if the source
# team is edited later, and it avoids a DB round-trip per agent step.
_teams: dict[str, WorkforceTeam] = {}


def _thread_config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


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

        if run.status not in (RunStatus.RUNNING, RunStatus.PAUSED_FOR_APPROVAL):
            continue

        if team is None:
            # The source workforce team was deleted -- there's genuinely
            # nothing to resume into, so this one has to terminate.
            run.status = RunStatus.ERROR
            run.final_report = "Workflow interrupted: its source workforce team no longer exists."
            run.updated_at = _now()
            for step in run.steps:
                if step.status in (StepStatus.RUNNING, StepStatus.AWAITING_APPROVAL, StepStatus.PENDING):
                    step.status = StepStatus.ERROR
            _persist_run(run)
            for pending_req in governance.list_pending():
                if pending_req.run_id == run.id:
                    governance.decide(
                        pending_req.id, GovernanceDecision.REJECT, reviewer="system",
                        notes="Auto-resolved: source workforce team no longer exists.",
                    )
            continue

        # AsyncSqliteSaver persists the LangGraph checkpoint itself (not just
        # the WorkflowRun's own status/steps), so a run that was running or
        # paused-for-approval at shutdown can pick back up from exactly
        # where it left off: as long as _teams[run.id] is populated (just
        # above), resume_after_decision()/resume_running_run() can rebuild
        # its graph on demand and reattach it to the checkpoint under the
        # same thread_id (== run_id). Nothing further to do here -- there's
        # deliberately no compiled-graph cache to warm (see _build_graph's
        # docstring for why caching one was actually a bug).


def _persist_run(run: WorkflowRun) -> None:
    _db.doc_upsert(_DOC_TABLE, run.id, run.model_dump(), created_at=run.created_at)


def get_run(run_id: str) -> WorkflowRun | None:
    return _runs.get(run_id)


def list_runs() -> list[WorkflowRun]:
    return sorted(_runs.values(), key=lambda r: r.created_at, reverse=True)


def is_resumable(run_id: str) -> bool:
    """True if enough state is known to rebuild this run's graph on demand
    (source team known, run not already terminal) -- not whether a compiled
    graph happens to be cached, since none is cached across calls."""
    run = _runs.get(run_id)
    return run_id in _teams and run is not None and run.status in (
        RunStatus.RUNNING, RunStatus.PAUSED_FOR_APPROVAL
    )


def _step_for(run: WorkflowRun, agent_id: str) -> StepResult:
    return next(s for s in run.steps if s.agent_id == agent_id)


# Loop engineering: each agent's real Thought->Action->Observation loop
# (app.services.react_core.BaseReActAgent, one archetype-specific instance
# per agents/<name>/base_agent.py) replaced the previous single-shot-per-
# attempt "call once, verify, blindly retry the whole call" loop that used
# to live here. Its iteration cap and stuck-loop guard now live per-
# archetype in agents/<name>/config.py's ReActConfig, not as one constant
# shared by every archetype regardless of what it actually does.


def _make_node(agent: AgentDefinition, collection_name: str, run_id: str, industry: str, team_id: str):
    harness = agent_harness.build_harness(agent.id, agent.archetype, collection_name)

    async def node(state: GraphState) -> GraphState:
        run = _runs[run_id]
        step = _step_for(run, agent.id)
        step.status = StepStatus.RUNNING
        step.started_at = _now()
        await manager.broadcast(
            run_id, {"type": "step_started", "agent_id": agent.id, "agent_name": agent.name}
        )
        span = tracing.start_span(run_id, agent.order, agent.id, agent.name, input_text=agent.goal)

        try:
            if agent.archetype.value == "human_review":
                output = state["outputs"].get("_latest", "")
            else:
                if team_budget.is_exceeded(team_id):
                    budget = team_budget.get_budget(team_id)
                    step.status = StepStatus.ERROR
                    run.status = RunStatus.ERROR
                    run.final_report = (
                        f"Run halted: team budget exceeded (${budget.current_spend_usd:.2f} of "
                        f"${budget.monthly_budget_usd:.2f} monthly cap). Raise the cap "
                        "(team_budget.set_monthly_budget) to resume."
                    )
                    run.updated_at = _now()
                    _persist_run(run)
                    raise team_budget.BudgetExceededError(
                        team_id, budget.current_spend_usd, budget.monthly_budget_usd
                    )

                # Context engineering: fetch more candidates than we intend to
                # use, then 0/1-knapsack-pack the ones that fit the harness's
                # token budget by actual relevance rank, instead of a flat
                # "first N" cutoff that ignores how expensive each chunk is.
                retrieved = memory_store.query(collection_name, agent.goal, n_results=6)
                knapsack_items = [
                    (str(i), cost_ledger.count_tokens(chunk), float(len(retrieved) - i))
                    for i, chunk in enumerate(retrieved)
                ]
                token_budget = harness.max_context_chars // 4  # ~chars-per-token rule of thumb
                selected = set(cost_ledger.knapsack_select(knapsack_items, budget=token_budget))
                context = "\n".join(chunk for i, chunk in enumerate(retrieved) if str(i) in selected)
                context = context or state["context"]

                # Uploaded documents and stored memory are untrusted input from the
                # LLM's perspective -- sanitize before it ever reaches a prompt.
                context = sanitize_text(harness.clamp_context(context), max_len=harness.max_context_chars)

                # Tool design: archetypes whose harness grants impact_analysis
                # get a real graph-derived signal folded into their context --
                # gated by the same permission boundary the harness defines,
                # validated/timeboxed by the tool registry, never able to
                # crash this node even if the graph lookup fails.
                if harness.can_use_tool("impact_analysis") and run.team_id:
                    team = _teams.get(run_id)
                    rules = team.source_role.business_rules if team else []
                    if rules:
                        result = agent_tools.registry.call(
                            "impact_analysis", {"label": rules[0], "kind": "rule"}, harness
                        )
                        if result.ok and result.output:
                            context += f"\n\nImpact analysis: {len(result.output)} related node(s) depend on '{rules[0][:80]}'."

                # Agent Skills (agentskills.io progressive disclosure): match
                # this task against registered skill *descriptions* only --
                # the full SKILL.md body stays unloaded for every skill that
                # doesn't activate -- and fold the body of whatever does
                # activate into context, capped so one skill can't crowd out
                # everything else in the prompt.
                for activation in skill_engine.activate_skills_for_task(agent.archetype.value, agent.goal, context):
                    skill_body = skill_engine.skill_body_for_prompt(activation.skill_id)
                    if skill_body:
                        context += f"\n\nSkill '{activation.skill_name}':\n{skill_body[:1500]}"

                past_corrections = learning.corrections_for(agent.archetype.value, industry, context=context)
                if past_corrections:
                    # Front-loaded: even the crude heuristic provider (which just takes the
                    # first few sentences of context) will surface these; a real LLM would
                    # weigh them regardless of position, but leading with them is still best practice.
                    # corrections_for() results are already sanitized at write time (see
                    # learning.record_correction), so no second pass needed here. Prefer the
                    # distilled guideline (an explicit "do this instead" rule extracted via
                    # diff) over the raw corrected_output -- a direct instruction is more
                    # actionable than a whole paragraph the agent has to infer a pattern from.
                    examples = "\n".join(
                        f"- {c.trigger_rule}: {c.guideline}" if c.guideline else f"- A past output was corrected to: {c.corrected_output[:200]}"
                        for c in past_corrections
                    )
                    context = f"Apply lessons from past human corrections:\n{examples}\n\n{context}"

                def _cached_complete(prompt: str, prompt_context: str) -> str:
                    # Same content-addressed cache as before ReAct agents
                    # existed -- keyed per call (now once per loop iteration,
                    # not just once per step), so an identical iteration
                    # (same archetype+prompt+context) still skips a redundant
                    # LLM call.
                    cache_key = _response_cache.key_for(agent.archetype.value, prompt, prompt_context)
                    cached = _response_cache.get(cache_key)
                    if cached is not None:
                        return cached
                    completion = _provider.complete(
                        prompt, wrap_as_context(prompt_context), run_id=run_id, agent_id=agent.id, team_id=team_id,
                    )
                    _response_cache.put(cache_key, completion)
                    return completion

                # Real ReAct execution: the model can genuinely choose to
                # call a tool and react to the observation, not just get
                # context pre-fetched before one single-shot call. Analyst
                # needs this role's real KPI list for its lookup_kpi tool
                # (see agents/analyst/base_agent.py); every other archetype
                # needs no extra construction kwargs.
                react_kwargs = {}
                if agent.archetype.value == "analyst":
                    team_for_kwargs = _teams.get(run_id)
                    if team_for_kwargs:
                        react_kwargs["kpis"] = team_for_kwargs.source_role.kpis

                react_agent = agent_loader.build_react_agent(agent.archetype, agent.id, agent.name, **react_kwargs)
                if react_agent is not None:
                    result = react_agent.run(agent.goal, agent.instructions, context, harness, _cached_complete)
                    output = result.output
                    verification = result.verification
                else:
                    # Fallback: agents/<name>/base_agent.py is missing or
                    # broken (e.g. a minimal deploy that didn't copy agents/
                    # in) -- degrade to a single direct call rather than
                    # ever failing the run over it.
                    output = _cached_complete(f"[{agent.name}] Goal: {agent.goal}\nInstructions: {agent.instructions}", context)
                    verification = output_verifier.verify(output, agent.archetype.value)

                if verification is not None:
                    # Record only the final outcome of this step (not every
                    # intermediate ReAct iteration) -- this is what makes
                    # "verification pass rate" (app.services.metrics) a
                    # meaningful per-step figure rather than double-counting
                    # iterations.
                    output_verifier.record(verification)

                output = harness.clamp_output(output)
        except Exception as exc:
            tracing.finish_span(span, status="error", error=str(exc))
            raise
        else:
            tracing.finish_span(span, status="complete", output_text=output)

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


async def _build_graph(team: WorkforceTeam, run_id: str):
    """Rebuilt on every call rather than cached: a compiled LangGraph object
    closes over its checkpointer, and reusing one across event loops (e.g.
    two HTTP requests that each get their own loop, as Starlette's
    TestClient does) crashes with "bound to a different event loop" the
    moment the checkpointer's internal Lock is touched from the new loop.
    Rebuilding is cheap (pure in-memory graph construction); the
    checkpointer itself is still reused via _get_checkpointer() whenever
    the loop hasn't changed.
    """
    graph = StateGraph(GraphState)
    ordered = sorted(team.agents, key=lambda a: a.order)
    collection_name = f"team-{team.id}"

    for agent in ordered:
        graph.add_node(agent.id, _make_node(agent, collection_name, run_id, team.source_role.industry, team.id))

    graph.add_edge(START, ordered[0].id)
    for prev, nxt in itertools.pairwise(ordered):
        graph.add_edge(prev.id, nxt.id)
    graph.add_edge(ordered[-1].id, END)

    interrupt_before = [a.id for a in ordered if a.requires_human_approval]
    checkpointer = await _get_checkpointer()
    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)


class ArchitectureNotApprovedError(RuntimeError):
    """Raised by start_run() for a team still in PENDING_APPROVAL -- the
    architecture review gate is enforced here, not just at the HTTP router,
    so a caller can't bypass it by going straight to the service layer."""


async def start_run(team: WorkforceTeam, seed_context: str = "") -> WorkflowRun:
    if team.architecture_status.value != "approved":
        raise ArchitectureNotApprovedError(
            f"workforce '{team.id}' architecture is '{team.architecture_status.value}' -- "
            "approve it (workforce_generator.approve_architecture) before starting a run"
        )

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

    compiled = await _build_graph(team, run.id)
    config = _thread_config(run.id)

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
        # Guardrail: integrations (work leaving the platform) only fire if
        # the run's actual final step was a Human Review that was approved
        # or approved-with-modification -- see app.services.permissions.
        # A run with no Human Review step at all (shouldn't happen given
        # workforce_generator always appends one, but this is the explicit
        # check rather than an assumption) never triggers integrations.
        final_step = run.steps[-1] if run.steps else None
        if team.integrations and permissions.can_trigger_integrations(final_step):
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
    compiled = await _build_graph(_teams[run_id], run_id)
    config = _thread_config(run_id)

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


async def resume_running_run(run_id: str) -> WorkflowRun:
    """Continues a run left with status RUNNING by a previous process
    (crashed mid-step rather than paused at a human-review checkpoint) --
    there's no pending governance decision to wait on, so this just
    re-invokes a freshly rebuilt graph against its persisted checkpoint,
    which LangGraph resumes from the last completed step."""
    run = _runs[run_id]
    compiled = await _build_graph(_teams[run_id], run_id)
    config = _thread_config(run_id)
    await compiled.ainvoke(None, config)
    await _sync_after_step(run, compiled, config)
    return run


_load_runs()
