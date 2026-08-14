from app.services import diagram_layout as dl


def _edges_of(pairs):
    return [(s, t) for s, t in pairs]


def test_sugiyama_layout_places_dag_nodes_in_increasing_layers():
    node_ids = ["a", "b", "c"]
    edges = _edges_of([("a", "b"), ("b", "c")])
    positions = dl.sugiyama_layout(node_ids, edges)
    assert positions["a"][1] < positions["b"][1] < positions["c"][1]


def test_sugiyama_layout_handles_cycles_without_raising():
    node_ids = ["a", "b", "c"]
    edges = _edges_of([("a", "b"), ("b", "c"), ("c", "a")])
    positions = dl.sugiyama_layout(node_ids, edges)
    assert set(positions.keys()) == set(node_ids)


def test_sugiyama_layout_empty_graph():
    assert dl.sugiyama_layout([], []) == {}


def test_force_directed_layout_places_all_nodes_within_bounds():
    node_ids = [f"n{i}" for i in range(8)]
    edges = _edges_of([(f"n{i}", f"n{i+1}") for i in range(7)])
    positions = dl.force_directed_layout(node_ids, edges, iterations=15, width=400, height=300)
    assert set(positions.keys()) == set(node_ids)
    for x, y in positions.values():
        assert 0 <= x <= 400
        assert 0 <= y <= 300


def test_force_directed_layout_is_deterministic_with_fixed_seed():
    node_ids = ["a", "b", "c"]
    edges = _edges_of([("a", "b")])
    p1 = dl.force_directed_layout(node_ids, edges, iterations=10, seed=42)
    p2 = dl.force_directed_layout(node_ids, edges, iterations=10, seed=42)
    assert p1 == p2


def test_to_mermaid_and_validate_round_trip():
    nodes = [{"id": "n0", "label": "Start"}, {"id": "n1", "label": "End"}]
    edges = [{"source": "n0", "target": "n1", "relation": "then"}]
    text = dl.to_mermaid(nodes, edges)
    ok, errors = dl.validate_mermaid(text)
    assert ok, errors


def test_validate_mermaid_rejects_undeclared_node_reference():
    bad = 'flowchart TD\n    A["x"]\n    A --> Z'
    ok, errors = dl.validate_mermaid(bad)
    assert not ok
    assert any("undeclared" in e for e in errors)


def test_validate_mermaid_rejects_missing_header():
    ok, errors = dl.validate_mermaid('A["x"]\nA --> B')
    assert not ok
    assert "header" in errors[0]


def test_cached_layout_returns_same_object_when_graph_unchanged():
    nodes = [{"id": "n0", "label": "A"}, {"id": "n1", "label": "B"}]
    edges = [{"source": "n0", "target": "n1", "relation": ""}]
    first = dl.cached_layout("test-graph-1", nodes, edges)
    second = dl.cached_layout("test-graph-1", nodes, edges)
    assert first == second


def test_cached_layout_recomputes_when_graph_changes():
    nodes_v1 = [{"id": "n0", "label": "A"}]
    nodes_v2 = [{"id": "n0", "label": "A"}, {"id": "n1", "label": "B"}]
    edges_v2 = [{"source": "n0", "target": "n1", "relation": ""}]
    layout_v1 = dl.cached_layout("test-graph-2", nodes_v1, [])
    layout_v2 = dl.cached_layout("test-graph-2", nodes_v2, edges_v2)
    assert "n1" not in layout_v1
    assert "n1" in layout_v2
