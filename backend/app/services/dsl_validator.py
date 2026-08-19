"""Deterministic topology, reachability, and safety validator for a
WorkflowGraphDSL -- runs before app.services.dsl_compiler ever turns a DSL
into real LangGraph code, so a malformed graph (dangling edge reference,
an unconditional cycle, an orphan/dead-end node, an undeclared tool, a
human checkpoint node with no matching interrupt_before entry) fails
loudly here with a specific, inspectable reason instead of silently
producing broken or unsafe generated code.

Reuses app.services.graph_algorithms (the same DAG/reachability toolkit
app.services.diagram_layout.sugiyama_layout is built on) rather than
reimplementing graph traversal.

── Cycles are not automatically errors ─────────────────────────────────
A conditional loop-back ("if confidence < 0.8, loop back to research") is
a deliberate, valid pattern -- LangGraph itself supports it via
conditional edges. What's actually unsafe is an *unconditional* cycle:
two direct edges that always run into each other with no condition ever
able to break out, which is a genuine infinite-loop deadlock. So only the
direct-edge subgraph (dsl.edges + dsl.fixed_edges) is checked for cycles;
conditional_edges are excluded from that check by design.
─────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from app.core.schemas import DSLValidationIssue, DSLValidationResult, WorkflowGraphDSL
from app.services import graph_algorithms

START = "__start__"
END = "__end__"
KNOWN_TOOLS = frozenset({"search_memory", "lookup_kpi", "impact_analysis", "web_search"})
KNOWN_OPERATORS = frozenset({"gte", "lte", "gt", "lt", "eq", "truthy", "falsy"})


def validate(dsl: WorkflowGraphDSL) -> DSLValidationResult:
    issues: list[DSLValidationIssue] = []

    if not dsl.nodes:
        issues.append(DSLValidationIssue(severity="error", code="no_nodes", message="Workflow has no nodes."))
        return DSLValidationResult(is_valid=False, issues=issues)

    node_ids = {n.id for n in dsl.nodes}
    all_ids = node_ids | {START, END}

    seen: set[str] = set()
    for n in dsl.nodes:
        if n.id in seen:
            issues.append(DSLValidationIssue(
                severity="error", code="duplicate_node_id", message=f"Duplicate node id '{n.id}'.", node_id=n.id,
            ))
        seen.add(n.id)
        if n.type.value == "tool" and n.tool not in KNOWN_TOOLS:
            issues.append(DSLValidationIssue(
                severity="error", code="unknown_tool",
                message=f"Node '{n.id}' references unknown tool '{n.tool}'. Known tools: {', '.join(sorted(KNOWN_TOOLS))}.",
                node_id=n.id,
            ))
        if n.type.value == "react_agent" and n.tool is not None and n.tool not in KNOWN_TOOLS:
            issues.append(DSLValidationIssue(
                severity="error", code="unknown_tool",
                message=f"Node '{n.id}' references unknown tool '{n.tool}'. Known tools: {', '.join(sorted(KNOWN_TOOLS))}.",
                node_id=n.id,
            ))

    direct_edges = [(e.source, e.target) for e in dsl.edges] + [(e.source, e.target) for e in dsl.fixed_edges]
    conditional_pairs: list[tuple[str, str]] = []
    for ce in dsl.conditional_edges:
        if ce.source not in all_ids:
            issues.append(DSLValidationIssue(
                severity="error", code="unknown_source",
                message=f"Conditional edge references unknown source node '{ce.source}'.", node_id=ce.source,
            ))
        if ce.operator not in KNOWN_OPERATORS:
            issues.append(DSLValidationIssue(
                severity="error", code="unknown_operator",
                message=f"Conditional edge on '{ce.source}' uses unknown operator '{ce.operator}'. "
                        f"Known operators: {', '.join(sorted(KNOWN_OPERATORS))}.",
                node_id=ce.source,
            ))
        if not ce.routes:
            issues.append(DSLValidationIssue(
                severity="error", code="empty_routes",
                message=f"Conditional edge on '{ce.source}' declares no routes.", node_id=ce.source,
            ))
        for outcome, target in ce.routes.items():
            if target not in all_ids:
                issues.append(DSLValidationIssue(
                    severity="error", code="unknown_target",
                    message=f"Conditional edge on '{ce.source}' routes '{outcome}' to unknown node '{target}'.",
                    node_id=ce.source,
                ))
            else:
                conditional_pairs.append((ce.source, target))

    for source, target in direct_edges:
        if source not in all_ids:
            issues.append(DSLValidationIssue(
                severity="error", code="unknown_source", message=f"Edge references unknown source node '{source}'.",
            ))
        if target not in all_ids:
            issues.append(DSLValidationIssue(
                severity="error", code="unknown_target", message=f"Edge references unknown target node '{target}'.",
            ))

    if any(i.severity == "error" for i in issues):
        # Topology is too broken (dangling references) to safely traverse
        # further -- reachability/dead-end analysis below would just
        # produce noise on top of an already-invalid graph.
        return DSLValidationResult(is_valid=False, issues=issues)

    direct_adj = graph_algorithms.build_adjacency(list(all_ids), direct_edges)
    if graph_algorithms.has_cycle(direct_adj):
        issues.append(DSLValidationIssue(
            severity="error", code="unconditional_cycle",
            message="Direct (unconditional) edges form a cycle with no way to exit -- this would deadlock at "
                    "runtime. Use a conditional_edge for any loop-back.",
        ))

    full_adj = graph_algorithms.build_adjacency(list(all_ids), direct_edges + conditional_pairs)
    reachable = graph_algorithms.bfs_reachable(full_adj, START)
    for nid in sorted(all_ids - {START}):
        if nid in reachable:
            continue
        issues.append(DSLValidationIssue(
            severity="error" if nid == END else "warning", code="unreachable_node",
            message=f"Node '{nid}' is not reachable from __start__.",
            node_id=nid if nid != END else None,
        ))

    has_outgoing = {s for s, _t in direct_edges + conditional_pairs}
    for n in dsl.nodes:
        if n.id not in has_outgoing:
            issues.append(DSLValidationIssue(
                severity="error", code="dead_end",
                message=f"Node '{n.id}' has no outgoing edge and can never reach __end__.", node_id=n.id,
            ))

    produced_keys = set(dsl.state_schema)
    for n in dsl.nodes:
        produced_keys.update(n.output_keys)
    for n in dsl.nodes:
        for key in n.input_keys:
            if key in produced_keys:
                continue
            issues.append(DSLValidationIssue(
                severity="warning", code="unbound_input_key",
                message=f"Node '{n.id}' reads state key '{key}', which is never produced by state_schema or "
                        "any node's output_keys.",
                node_id=n.id,
            ))
    for ce in dsl.conditional_edges:
        if ce.condition_key not in dsl.state_schema and ce.condition_key not in produced_keys:
            issues.append(DSLValidationIssue(
                severity="warning", code="unbound_condition_key",
                message=f"Conditional edge on '{ce.source}' evaluates state key '{ce.condition_key}', which is "
                        "never declared in state_schema or produced by any node.",
                node_id=ce.source,
            ))

    for n in dsl.nodes:
        gated = n.type.value == "human_review" or n.requires_human_approval
        if gated and n.id not in dsl.interrupt_before:
            issues.append(DSLValidationIssue(
                severity="warning", code="missing_interrupt",
                message=f"Node '{n.id}' is a human checkpoint but is not listed in interrupt_before -- it would "
                        "run without actually pausing for approval.",
                node_id=n.id,
            ))

    is_valid = not any(i.severity == "error" for i in issues)
    return DSLValidationResult(is_valid=is_valid, issues=issues)
