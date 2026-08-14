from app.services import bi_engine, knowledge_graph, workforce_generator


def test_build_graph_includes_expected_node_kinds():
    role = bi_engine.analyze_document(
        "kg.md", "# KG Role\n## KPIs\n- Some KPI\n## Responsibilities\n- Do a thing\n"
    )
    workforce_generator.generate_workforce(role)

    graph = knowledge_graph.build_graph()
    kinds = {n["kind"] for n in graph["nodes"]}
    assert "role" in kinds
    assert "agent" in kinds
    assert "workforce" in kinds
    assert len(graph["edges"]) > 0


def test_shared_kpi_links_two_roles_to_the_same_node():
    role_a = bi_engine.analyze_document("a.md", "# Role A\n## KPIs\n- Shared Metric\n")
    role_b = bi_engine.analyze_document("b.md", "# Role B\n## KPIs\n- Shared Metric\n")
    workforce_generator.generate_workforce(role_a)
    workforce_generator.generate_workforce(role_b)

    graph = knowledge_graph.build_graph()
    kpi_nodes = [n for n in graph["nodes"] if n["kind"] == "kpi" and n["label"] == "Shared Metric"]
    assert len(kpi_nodes) == 1  # same label collapses to one node, not duplicated per role
    assert kpi_nodes[0]["weight"] >= 2


def test_department_summary_groups_by_industry():
    role = bi_engine.analyze_document(
        "ins.md", "# Underwriter\n## Responsibilities\n- Review insurance policy applications\n"
    )
    workforce_generator.generate_workforce(role)

    summary = knowledge_graph.department_summary()
    insurance = next((s for s in summary if s["department"] == "Insurance"), None)
    assert insurance is not None
    assert "Underwriter" in insurance["roles"]


def test_impact_analysis_finds_downstream_role_from_shared_rule():
    role = bi_engine.analyze_document(
        "impact.md",
        "# Impact Role\n## Business Rules\n- All refunds over $500 require manager approval\n",
    )
    workforce_generator.generate_workforce(role)
    graph = knowledge_graph.build_graph()

    rule_node = next(n for n in graph["nodes"] if n["kind"] == "rule")
    affected = knowledge_graph.impact_analysis(rule_node["id"])
    affected_kinds = {a["kind"] for a in affected}
    assert "role" in affected_kinds


def test_topological_pipeline_order_matches_declared_order():
    role = bi_engine.analyze_document(
        "topo.md", "# Topo Role\n## Responsibilities\n- Investigate root cause issues\n"
    )
    team = workforce_generator.generate_workforce(role)
    ordered_names = [a.name for a in sorted(team.agents, key=lambda a: a.order)]

    order = knowledge_graph.topological_pipeline_order(team.id)
    assert order == ordered_names


def test_topological_pipeline_order_none_for_unknown_team():
    assert knowledge_graph.topological_pipeline_order("does-not-exist") is None


def test_most_central_nodes_ranks_shared_rule_above_unique_one():
    shared_rule = "Every export must be logged for audit purposes"
    role_a = bi_engine.analyze_document("central-a.md", f"# Role A\n## Business Rules\n- {shared_rule}\n")
    role_b = bi_engine.analyze_document("central-b.md", f"# Role B\n## Business Rules\n- {shared_rule}\n- Unique rule only for B\n")
    workforce_generator.generate_workforce(role_a)
    workforce_generator.generate_workforce(role_b)

    top_rules = knowledge_graph.most_central_nodes(kind="rule", top_n=5)
    labels = [r["label"] for r in top_rules]
    assert shared_rule in labels
    assert labels.index(shared_rule) < labels.index("Unique rule only for B")
