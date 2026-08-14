from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import get_current_user
from app.services import cost_ledger, diagram_layout, knowledge_graph, learning, model_router

router = APIRouter(prefix="/api/insights", tags=["insights"], dependencies=[Depends(get_current_user)])


@router.get("/knowledge-graph")
async def get_knowledge_graph() -> dict:
    return knowledge_graph.build_graph()


@router.get("/knowledge-graph/diagram")
async def get_knowledge_graph_diagram(hierarchical: bool = True) -> dict:
    """Node/edge graph plus x/y layout positions (Sugiyama for hierarchical,
    Barnes-Hut force-directed otherwise) and a validated Mermaid rendering,
    cached and only recomputed when the underlying graph actually changes."""
    graph = knowledge_graph.build_graph()
    positions = diagram_layout.cached_layout("org-knowledge-graph", graph["nodes"], graph["edges"], hierarchical=hierarchical)
    mermaid = diagram_layout.to_mermaid(graph["nodes"], graph["edges"])
    valid, errors = diagram_layout.validate_mermaid(mermaid)
    return {
        "nodes": graph["nodes"], "edges": graph["edges"],
        "positions": {node_id: {"x": x, "y": y} for node_id, (x, y) in positions.items()},
        "mermaid": mermaid, "mermaid_valid": valid, "mermaid_errors": errors,
    }


@router.get("/departments")
async def get_departments() -> list[dict]:
    return knowledge_graph.department_summary()


@router.get("/impact-analysis")
async def get_impact_analysis(kind: str, label: str, max_depth: int = 3) -> list[dict]:
    """Which nodes (transitively) depend on a given rule/KPI/skill/document
    -- e.g. "if this business rule changes, which roles/agents are affected?"."""
    node_id = knowledge_graph.node_id(kind, label)
    return knowledge_graph.impact_analysis(node_id, max_depth=max_depth)


@router.get("/central-nodes")
async def get_central_nodes(kind: str | None = None, top_n: int = 10) -> list[dict]:
    """PageRank-ranked nodes -- which rules/KPIs/skills/roles are most
    structurally central (shared across the most roles), not just most recent."""
    return knowledge_graph.most_central_nodes(kind=kind, top_n=top_n)


@router.get("/pipeline-order/{team_id}")
async def get_pipeline_order(team_id: str) -> dict:
    order = knowledge_graph.topological_pipeline_order(team_id)
    if order is None:
        raise HTTPException(status_code=409, detail="No valid execution order (unknown team, or a cyclic dependency graph)")
    return {"order": order}


@router.get("/learning", response_model=list[learning.LearningRecord])
async def get_learning_records() -> list[learning.LearningRecord]:
    return learning.all_records()


@router.get("/learning/stats")
async def get_learning_stats() -> dict:
    return learning.stats()


@router.get("/cost-ledger")
async def get_cost_ledger(limit: int = 200) -> list[dict]:
    return cost_ledger.recent_ledger(limit=limit)


@router.get("/cost-ledger/{run_id}")
async def get_cost_ledger_for_run(run_id: str) -> dict:
    return {"run_id": run_id, "total_cost_usd": cost_ledger.total_cost_for_run(run_id)}


@router.get("/model-router-stats")
async def get_model_router_stats() -> dict:
    """How many calls were routed to a cheap vs. premium model, and why --
    see app.services.model_router."""
    return model_router.get_stats()
