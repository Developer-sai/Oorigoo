"""Knowledge Graph & Organization Mapping.

Not a graph database -- an honest graph built from data Oorigoo already
holds (every role it has extracted and every workforce it has generated).
Roles connect to departments, source documents, KPIs, business rules, and
required skills; workforces connect to their agents, and agents in a
pipeline connect to each other in execution order. Because multiple roles
can share the same KPI/rule/skill/document node, the graph naturally
surfaces cross-role and cross-department connections -- this is the
organization-mapping view.

── CS techniques applied ───────────────────────────────────────────────────
The node/edge set is persisted to SQLite (app.core.db graph_nodes/
graph_edges) as an adjacency list, instead of being rebuilt from scratch in
RAM on every API call -- `build_graph()` is still the source of truth (it
recomputes from workforce_generator's teams, which is the actual mutable
data), but the persisted copy is what analytical queries below run against,
so BFS/topo-sort/PageRank don't each have to re-walk every team/role/agent.

- BFS impact analysis: "if this KPI/rule changes, what's affected?"
- Kahn's topological sort: valid execution order for an agent pipeline,
  detecting cycles in "precedes" edges instead of assuming order is valid.
- PageRank: which rules/KPIs/skills are most central across the org --
  shared by the most roles, not just present in the most recent one.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib

from app.core import db as _db
from app.core.utils import now_iso as _now_iso
from app.services import graph_algorithms, workforce_generator


def _node_id(kind: str, label: str) -> str:
    digest = hashlib.md5(label.lower().strip().encode("utf-8")).hexdigest()[:10]
    return f"{kind}:{digest}"


def node_id(kind: str, label: str) -> str:
    """Public alias of _node_id -- lets other modules (e.g. app.services.
    agent_tools) resolve a node id from a (kind, label) pair to call
    impact_analysis()/most_central_nodes() without reaching into a
    private function."""
    return _node_id(kind, label)


def _edge_id(source: str, target: str, relation: str) -> str:
    return hashlib.md5(f"{source}|{target}|{relation}".encode("utf-8")).hexdigest()


def build_graph(persist: bool = True) -> dict:
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def add_node(kind: str, label: str, **extra) -> str:
        node_id = _node_id(kind, label)
        if node_id in nodes:
            nodes[node_id]["weight"] = nodes[node_id].get("weight", 1) + 1
        else:
            nodes[node_id] = {"id": node_id, "kind": kind, "label": label, "weight": 1, **extra}
        return node_id

    def add_edge(source: str, target: str, relation: str) -> None:
        edges.append({"source": source, "target": target, "relation": relation})

    for team in workforce_generator.list_teams():
        role = team.source_role
        role_id = add_node("role", role.role_title, industry=role.industry)
        dept_id = add_node("department", role.industry)
        add_edge(role_id, dept_id, "belongs_to")

        wf_id = add_node("workforce", team.name)
        add_edge(wf_id, role_id, "generated_from")

        ordered_agents = sorted(team.agents, key=lambda a: a.order)
        prev_agent_id: str | None = None
        for agent in ordered_agents:
            agent_id = add_node("agent", agent.name, archetype=agent.archetype.value)
            add_edge(wf_id, agent_id, "has_agent")
            if prev_agent_id is not None:
                add_edge(prev_agent_id, agent_id, "precedes")
            prev_agent_id = agent_id

        for doc in {d.strip() for d in role.source_document.split(",") if d.strip()}:
            doc_id = add_node("document", doc)
            add_edge(role_id, doc_id, "sourced_from")

        for kpi in role.kpis:
            add_edge(role_id, add_node("kpi", kpi), "has_kpi")

        for rule in role.business_rules:
            add_edge(role_id, add_node("rule", rule), "follows_rule")

        for skill in role.required_skills:
            add_edge(role_id, add_node("skill", skill), "requires_skill")

    if persist:
        _persist_graph(nodes, edges)

    return {"nodes": list(nodes.values()), "edges": edges}


def _persist_graph(nodes: dict[str, dict], edges: list[dict]) -> None:
    _db.graph_clear()
    now = _now_iso()
    for node in nodes.values():
        extra = {k: v for k, v in node.items() if k not in ("id", "kind", "label", "weight")}
        _db.graph_upsert_node(node["id"], node["kind"], node["label"], node["weight"], extra, now)
    for edge in edges:
        edge_id = _edge_id(edge["source"], edge["target"], edge["relation"])
        _db.graph_upsert_edge(edge_id, edge["source"], edge["target"], edge["relation"], now)


def _load_adjacency(relations: set[str] | None = None, reverse: bool = False) -> graph_algorithms.Adjacency:
    """Adjacency list from the persisted graph. `relations`, if given,
    restricts to edges of those relation types (e.g. just "precedes" for
    pipeline ordering). `reverse` swaps source/target -- every edge in this
    graph points from the thing that *has* a property to the property
    itself (role --follows_rule--> rule), so "what depends on this rule"
    needs to walk edges backwards, not forwards.
    """
    db_nodes = _db.graph_all_nodes()
    db_edges = _db.graph_all_edges()
    node_ids = [n["id"] for n in db_nodes]
    edge_pairs = [
        (e["target"], e["source"]) if reverse else (e["source"], e["target"])
        for e in db_edges
        if relations is None or e["relation"] in relations
    ]
    return graph_algorithms.build_adjacency(node_ids, edge_pairs)


# --------------------------------------------------------------------------
# BFS impact analysis
# --------------------------------------------------------------------------

def impact_analysis(node_id: str, max_depth: int = 3) -> list[dict]:
    """Everything that (transitively) depends on `node_id` within
    `max_depth` hops -- e.g. "if this business rule changes, which roles/
    workforces/agents does it ripple into?" Returns [{id, kind, label,
    depth}], nearest first. Walks edges in reverse (see _load_adjacency):
    a role has an edge *to* the rules/KPIs/skills it references, so the
    rule's dependents are found by following those edges backwards, not
    forwards from the rule.
    """
    build_graph()  # ensure the persisted graph reflects the current team set
    adj = _load_adjacency(reverse=True)
    depths = graph_algorithms.bfs_reachable(adj, node_id, max_depth=max_depth)
    by_id = {n["id"]: n for n in _db.graph_all_nodes()}
    affected = [
        {"id": nid, "kind": by_id[nid]["kind"], "label": by_id[nid]["label"], "depth": depth}
        for nid, depth in depths.items()
        if nid != node_id and nid in by_id
    ]
    return sorted(affected, key=lambda a: a["depth"])


# --------------------------------------------------------------------------
# Kahn's topological sort -- agent pipeline execution order
# --------------------------------------------------------------------------

def topological_pipeline_order(team_id: str) -> list[str] | None:
    """Valid agent execution order for a workforce team, derived from
    "precedes" edges rather than assumed from the `order` field -- returns
    None if the dependency graph has a cycle (no valid order exists)."""
    team = workforce_generator.get_team(team_id)
    if team is None:
        return None
    build_graph()  # ensure the persisted graph reflects the current team set
    agent_ids = {_node_id("agent", a.name) for a in team.agents}
    adj = _load_adjacency(relations={"precedes"})
    restricted = {n: [t for t in targets if t in agent_ids] for n, targets in adj.items() if n in agent_ids}
    order = graph_algorithms.topological_sort(restricted)
    if order is None:
        return None
    by_id = {n["id"]: n for n in _db.graph_all_nodes()}
    return [by_id[n]["label"] for n in order if n in by_id]


# --------------------------------------------------------------------------
# PageRank -- centrality across the whole org graph
# --------------------------------------------------------------------------

def most_central_nodes(kind: str | None = None, top_n: int = 10) -> list[dict]:
    """Ranks nodes by PageRank over the full graph -- which rules/KPIs/
    skills/roles are structurally most important (shared by the most other
    nodes), not just most recently added."""
    build_graph()  # ensure the persisted graph reflects the current team set
    adj = _load_adjacency()
    scores = graph_algorithms.pagerank(adj)
    by_id = {n["id"]: n for n in _db.graph_all_nodes()}
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    out = []
    for node_id, score in ranked:
        node = by_id.get(node_id)
        if node is None or (kind is not None and node["kind"] != kind):
            continue
        out.append({"id": node_id, "kind": node["kind"], "label": node["label"], "score": round(score, 6)})
        if len(out) >= top_n:
            break
    return out


def department_summary() -> list[dict]:
    """Organization-mapping view: roles grouped by department/industry."""
    graph = build_graph()
    by_dept: dict[str, list[str]] = {}
    for node in graph["nodes"]:
        if node["kind"] == "role":
            by_dept.setdefault(node.get("industry", "General"), []).append(node["label"])

    summaries = [
        {"department": dept, "role_count": len(roles), "roles": roles}
        for dept, roles in by_dept.items()
    ]
    return sorted(summaries, key=lambda s: -s["role_count"])
