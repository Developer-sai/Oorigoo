"""Knowledge Graph & Organization Mapping.

Not a graph database -- an honest in-process graph built from data Oorigoo
already holds (every role it has extracted and every workforce it has
generated). Roles connect to departments, source documents, KPIs, business
rules, and required skills; workforces connect to their agents. Because
multiple roles can share the same KPI/rule/skill/document node, the graph
naturally surfaces cross-role and cross-department connections -- this is
the organization-mapping view.
"""
from __future__ import annotations

import hashlib

from app.services import workforce_generator


def _node_id(kind: str, label: str) -> str:
    digest = hashlib.md5(label.lower().strip().encode("utf-8")).hexdigest()[:10]
    return f"{kind}:{digest}"


def build_graph() -> dict:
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

        for agent in team.agents:
            agent_id = add_node("agent", agent.name, archetype=agent.archetype.value)
            add_edge(wf_id, agent_id, "has_agent")

        for doc in {d.strip() for d in role.source_document.split(",") if d.strip()}:
            doc_id = add_node("document", doc)
            add_edge(role_id, doc_id, "sourced_from")

        for kpi in role.kpis:
            add_edge(role_id, add_node("kpi", kpi), "has_kpi")

        for rule in role.business_rules:
            add_edge(role_id, add_node("rule", rule), "follows_rule")

        for skill in role.required_skills:
            add_edge(role_id, add_node("skill", skill), "requires_skill")

    return {"nodes": list(nodes.values()), "edges": edges}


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
