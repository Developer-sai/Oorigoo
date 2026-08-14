"""Orchestration patterns: one agent, a fixed pipeline (planner), or a
dependency graph -- each fails differently, and picking one is a real
architectural decision, not just a config knob. This module makes the
three patterns Oorigoo can express explicit, with the actual failure mode
of each documented next to its implementation instead of only in a design
doc that drifts out of sync with the code.
"""
from __future__ import annotations

from enum import Enum

from app.core.schemas import AgentArchetype, AgentDefinition, WorkforceTeam
from app.services import knowledge_graph


class OrchestrationStrategy(str, Enum):
    SINGLE_AGENT = "single_agent"
    LINEAR_PIPELINE = "linear_pipeline"
    DEPENDENCY_GRAPH = "dependency_graph"


FAILURE_MODES: dict[OrchestrationStrategy, str] = {
    OrchestrationStrategy.SINGLE_AGENT: (
        "Single point of failure: the one agent's output IS the recommendation. "
        "No cross-checking (Quality/Compliance/Security never run), so a bad output "
        "reaches Human Review with nothing having caught it first."
    ),
    OrchestrationStrategy.LINEAR_PIPELINE: (
        "Cascading failure: each agent's output feeds the next, so an early bad step "
        "(e.g. Research surfaces wrong context) propagates and compounds through every "
        "later step instead of being isolated -- but the failure is at least always "
        "attributable to a single, known step index."
    ),
    OrchestrationStrategy.DEPENDENCY_GRAPH: (
        "Coordination overhead and a possible-no-valid-order failure: if the declared "
        "dependencies contain a cycle, there is no valid execution order at all "
        "(topological_pipeline_order returns None) and the run cannot start -- caught "
        "before execution rather than deadlocking mid-run, but it does mean dependency "
        "declarations must be kept genuinely acyclic."
    ),
}


def plan(team: WorkforceTeam, strategy: OrchestrationStrategy) -> list[AgentDefinition] | None:
    """Returns the ordered agent list for this strategy, or None if the
    strategy can't produce a valid order (currently only possible for
    DEPENDENCY_GRAPH, when the declared dependency graph has a cycle)."""
    ordered = sorted(team.agents, key=lambda a: a.order)

    if strategy == OrchestrationStrategy.SINGLE_AGENT:
        specialist = next((a for a in ordered if a.archetype == AgentArchetype.SPECIALIST), None)
        review = next((a for a in ordered if a.archetype == AgentArchetype.HUMAN_REVIEW), None)
        return [a for a in (specialist, review) if a is not None]

    if strategy == OrchestrationStrategy.LINEAR_PIPELINE:
        return ordered

    if strategy == OrchestrationStrategy.DEPENDENCY_GRAPH:
        label_order = knowledge_graph.topological_pipeline_order(team.id)
        if label_order is None:
            return None
        by_name = {a.name: a for a in ordered}
        return [by_name[name] for name in label_order if name in by_name]

    raise ValueError(f"unknown orchestration strategy: {strategy}")


def describe_failure_mode(strategy: OrchestrationStrategy) -> str:
    return FAILURE_MODES[strategy]
