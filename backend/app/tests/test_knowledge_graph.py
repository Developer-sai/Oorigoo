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
