"""Generic graph algorithms shared across Oorigoo's graph-shaped features:
the org/knowledge graph (knowledge_graph.py), document/clause importance
ranking (bi_engine.py), IaC resource dependency ordering (iac_generator.py),
and diagram layout cycle-handling (diagram_layout.py).

Deliberately dependency-free (stdlib only) and operates on a plain
adjacency-list representation (`dict[node_id, list[node_id]]`) so any
caller can build one from whatever it already has -- SQLite rows, Pydantic
models, dataclasses -- without needing a graph library or a shared node type.
"""
from __future__ import annotations

from collections import deque

Adjacency = dict[str, list[str]]


def build_adjacency(nodes: list[str], edges: list[tuple[str, str]]) -> Adjacency:
    adj: Adjacency = {n: [] for n in nodes}
    for source, target in edges:
        adj.setdefault(source, []).append(target)
        adj.setdefault(target, [])
    return adj


def bfs_reachable(adj: Adjacency, start: str, max_depth: int | None = None) -> dict[str, int]:
    """Breadth-first traversal from `start`. Returns {node: depth}.

    This is the "impact analysis" primitive: if a KPI/rule/resource node
    changes, everything reachable from it in the graph is potentially
    affected, and BFS gives the shortest number of hops to each of them.
    """
    if start not in adj:
        return {}
    depths: dict[str, int] = {start: 0}
    queue: deque[str] = deque([start])
    while queue:
        node = queue.popleft()
        depth = depths[node]
        if max_depth is not None and depth >= max_depth:
            continue
        for neighbor in adj.get(node, []):
            if neighbor not in depths:
                depths[neighbor] = depth + 1
                queue.append(neighbor)
    return depths


def has_cycle(adj: Adjacency) -> bool:
    """DFS-based cycle detection (white/gray/black coloring)."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in adj}

    def visit(node: str) -> bool:
        color[node] = GRAY
        for neighbor in adj.get(node, []):
            if color.get(neighbor, WHITE) == GRAY:
                return True
            if color.get(neighbor, WHITE) == WHITE and visit(neighbor):
                return True
        color[node] = BLACK
        return False

    return any(color[n] == WHITE and visit(n) for n in list(adj))


def topological_sort(adj: Adjacency) -> list[str] | None:
    """Kahn's algorithm. Returns a valid execution/creation order, or None
    if the graph has a cycle (no valid order exists)."""
    in_degree = {n: 0 for n in adj}
    for node, targets in adj.items():
        for t in targets:
            in_degree[t] = in_degree.get(t, 0) + 1
            in_degree.setdefault(node, in_degree.get(node, 0))

    queue: deque[str] = deque(sorted(n for n, d in in_degree.items() if d == 0))
    order: list[str] = []
    remaining = dict(in_degree)

    while queue:
        node = queue.popleft()
        order.append(node)
        for neighbor in sorted(adj.get(node, [])):
            remaining[neighbor] -= 1
            if remaining[neighbor] == 0:
                queue.append(neighbor)

    return order if len(order) == len(in_degree) else None


def pagerank(adj: Adjacency, damping: float = 0.85, iterations: int = 20) -> dict[str, float]:
    """Standard power-iteration PageRank with dangling-node redistribution.

    Used to rank node importance in any of Oorigoo's graphs: which business
    rules govern the most roles (org graph), which clauses/sections matter
    most when a document has to be truncated to fit a token budget
    (document graph), which files/symbols are most central (code graph).
    """
    nodes = list(adj.keys())
    n = len(nodes)
    if n == 0:
        return {}
    rank = {node: 1.0 / n for node in nodes}

    for _ in range(iterations):
        new_rank = {node: (1.0 - damping) / n for node in nodes}
        for node in nodes:
            out_links = adj.get(node, [])
            if not out_links:
                # Dangling node: redistribute its rank evenly across all
                # nodes instead of letting it leak out of the system.
                share = damping * rank[node] / n
                for target in nodes:
                    new_rank[target] += share
                continue
            share = damping * rank[node] / len(out_links)
            for target in out_links:
                if target in new_rank:
                    new_rank[target] += share
        rank = new_rank

    return rank
