from app.services import graph_algorithms


def _adj(nodes, edges):
    return graph_algorithms.build_adjacency(nodes, edges)


def test_bfs_reachable_finds_all_downstream_nodes():
    adj = _adj(["a", "b", "c", "d"], [("a", "b"), ("b", "c"), ("c", "d")])
    depths = graph_algorithms.bfs_reachable(adj, "a")
    assert depths == {"a": 0, "b": 1, "c": 2, "d": 3}


def test_bfs_reachable_respects_max_depth():
    adj = _adj(["a", "b", "c"], [("a", "b"), ("b", "c")])
    depths = graph_algorithms.bfs_reachable(adj, "a", max_depth=1)
    assert "c" not in depths
    assert depths == {"a": 0, "b": 1}


def test_bfs_reachable_unknown_start_is_empty():
    adj = _adj(["a"], [])
    assert graph_algorithms.bfs_reachable(adj, "nope") == {}


def test_has_cycle_detects_cycle():
    adj = _adj(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])
    assert graph_algorithms.has_cycle(adj) is True


def test_has_cycle_false_for_dag():
    adj = _adj(["a", "b", "c"], [("a", "b"), ("a", "c")])
    assert graph_algorithms.has_cycle(adj) is False


def test_topological_sort_valid_order_respects_dependencies():
    adj = _adj(["a", "b", "c"], [("a", "b"), ("b", "c")])
    order = graph_algorithms.topological_sort(adj)
    assert order.index("a") < order.index("b") < order.index("c")


def test_topological_sort_returns_none_for_cycle():
    adj = _adj(["a", "b"], [("a", "b"), ("b", "a")])
    assert graph_algorithms.topological_sort(adj) is None


def test_pagerank_ranks_more_referenced_node_higher():
    # b and c both point to "hub" -- hub should outrank the leaves.
    adj = _adj(["a", "b", "c", "hub"], [("a", "hub"), ("b", "hub"), ("c", "hub")])
    scores = graph_algorithms.pagerank(adj)
    assert scores["hub"] > scores["a"]
    assert scores["hub"] > scores["b"]


def test_pagerank_empty_graph_returns_empty():
    assert graph_algorithms.pagerank({}) == {}
