"""Architecture-diagram layout: turns the raw {nodes, edges} graph shape
(the same one app.services.knowledge_graph.build_graph() returns) into
actual x/y coordinates, plus a Mermaid renderer with a round-trip syntax
validator so the frontend never receives unparseable diagram text.

── CS techniques applied ───────────────────────────────────────────────────
1. Sugiyama layered layout (cycle removal, longest-path rank assignment,
   barycenter crossing minimization, coordinate assignment) for
   hierarchical graphs -- org charts, agent pipelines.
2. Force-directed layout (Fruchterman-Reingold) with Barnes-Hut
   quadtree-approximated repulsion (O(n log n), not the naive O(n^2)
   all-pairs) for non-hierarchical graphs -- agent collaboration webs,
   cross-department dependency graphs -- where Sugiyama's DAG assumption
   doesn't fit.
3. Incremental re-layout: a Merkle-style content hash of the node/edge set
   short-circuits recomputation when nothing about the graph's structure
   changed, so a diagram doesn't visually jitter on every re-render.
4. Mermaid AST validator: a small round-trip parser that checks every edge
   references a declared node and the header is well-formed, before the
   generated string is ever sent to the frontend for rendering.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re

from app.services import graph_algorithms
from app.services.graph_algorithms import Adjacency

# ---------------------------------------------------------------------------
# Sugiyama layered layout
# ---------------------------------------------------------------------------

def _remove_cycles(adj: Adjacency) -> Adjacency:
    """DFS-based feedback-arc-set heuristic: reverse each back-edge found
    during a DFS traversal, producing a DAG suitable for layered layout."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in adj}
    acyclic: Adjacency = {n: list(targets) for n, targets in adj.items()}

    def visit(node: str) -> None:
        color[node] = GRAY
        for target in list(acyclic[node]):
            if color.get(target, WHITE) == GRAY:
                acyclic[node].remove(target)
                acyclic.setdefault(target, []).append(node)
            elif color.get(target, WHITE) == WHITE:
                visit(target)
        color[node] = BLACK

    for node in list(adj):
        if color[node] == WHITE:
            visit(node)
    return acyclic


def _assign_layers(adj: Adjacency) -> dict[str, int]:
    """Longest-path layering: layer(n) = length of the longest path from
    any source node to n, computed in one topologically-ordered pass."""
    order = graph_algorithms.topological_sort(adj)
    if order is None:
        raise ValueError("graph still cyclic after feedback-arc-set removal")
    layer = {n: 0 for n in adj}
    for node in order:
        for target in adj.get(node, []):
            layer[target] = max(layer.get(target, 0), layer[node] + 1)
    return layer


def _minimize_crossings(adj: Adjacency, layer: dict[str, int], passes: int = 4) -> dict[int, list[str]]:
    """Barycenter heuristic: repeatedly reorders each layer by the average
    position of each node's neighbors in adjacent layers."""
    reverse_adj: dict[str, list[str]] = {n: [] for n in adj}
    for node, targets in adj.items():
        for target in targets:
            reverse_adj.setdefault(target, []).append(node)

    order: dict[int, list[str]] = {}
    for node, l in layer.items():
        order.setdefault(l, []).append(node)

    position = {node: i for nodes in order.values() for i, node in enumerate(nodes)}

    for _ in range(passes):
        for l in sorted(order):
            def barycenter(node: str) -> float:
                neighbors = reverse_adj.get(node, []) + adj.get(node, [])
                positions = [position[n] for n in neighbors if n in position]
                return (sum(positions) / len(positions)) if positions else position[node]

            order[l] = sorted(order[l], key=barycenter)
            for i, node in enumerate(order[l]):
                position[node] = i
    return order


def sugiyama_layout(
    node_ids: list[str], edges: list[tuple[str, str]], layer_height: float = 120.0, node_spacing: float = 160.0
) -> dict[str, tuple[float, float]]:
    if not node_ids:
        return {}
    adj = graph_algorithms.build_adjacency(node_ids, edges)
    if graph_algorithms.has_cycle(adj):
        adj = _remove_cycles(adj)
    layer = _assign_layers(adj)
    ordered_layers = _minimize_crossings(adj, layer)

    positions: dict[str, tuple[float, float]] = {}
    for l, ordered_nodes in ordered_layers.items():
        width = len(ordered_nodes) * node_spacing
        for i, node in enumerate(ordered_nodes):
            positions[node] = (i * node_spacing - width / 2, l * layer_height)
    return positions


# ---------------------------------------------------------------------------
# Force-directed layout with Barnes-Hut approximated repulsion
# ---------------------------------------------------------------------------

class _QuadTreeNode:
    __slots__ = ("x_min", "y_min", "x_max", "y_max", "mass", "com_x", "com_y", "body", "children")

    def __init__(self, x_min: float, y_min: float, x_max: float, y_max: float) -> None:
        self.x_min, self.y_min, self.x_max, self.y_max = x_min, y_min, x_max, y_max
        self.mass = 0
        self.com_x = 0.0
        self.com_y = 0.0
        self.body: tuple[str, float, float] | None = None
        self.children: list["_QuadTreeNode"] | None = None

    def _quadrant_for(self, x: float, y: float) -> "_QuadTreeNode":
        assert self.children is not None
        mx, my = (self.x_min + self.x_max) / 2, (self.y_min + self.y_max) / 2
        idx = (0 if x < mx else 1) + (0 if y < my else 2)
        return self.children[idx]

    def _subdivide(self) -> None:
        mx, my = (self.x_min + self.x_max) / 2, (self.y_min + self.y_max) / 2
        self.children = [
            _QuadTreeNode(self.x_min, self.y_min, mx, my),
            _QuadTreeNode(mx, self.y_min, self.x_max, my),
            _QuadTreeNode(self.x_min, my, mx, self.y_max),
            _QuadTreeNode(mx, my, self.x_max, self.y_max),
        ]

    def insert(self, body: tuple[str, float, float]) -> None:
        _, x, y = body
        if self.mass == 0 and self.children is None:
            self.body = body
            self.mass = 1
            self.com_x, self.com_y = x, y
            return
        if self.children is None:
            self._subdivide()
            if self.body is not None:
                self._quadrant_for(self.body[1], self.body[2]).insert(self.body)
                self.body = None
        self._quadrant_for(x, y).insert(body)
        self.mass += 1
        self.com_x += (x - self.com_x) / self.mass
        self.com_y += (y - self.com_y) / self.mass

    def repulsive_force(self, x: float, y: float, theta: float, k: float) -> tuple[float, float]:
        if self.mass == 0:
            return 0.0, 0.0
        if self.body is not None:
            if self.body[1] == x and self.body[2] == y:
                return 0.0, 0.0
            dx, dy = x - self.body[1], y - self.body[2]
            dist = math.hypot(dx, dy) or 0.01
            force = (k * k) / dist
            return force * dx / dist, force * dy / dist

        size = self.x_max - self.x_min
        dx, dy = x - self.com_x, y - self.com_y
        dist = math.hypot(dx, dy) or 0.01
        if size / dist < theta:
            # Far enough away: treat this whole quadrant as one aggregate mass
            # at its center of mass -- the Barnes-Hut approximation that
            # turns O(n^2) all-pairs repulsion into O(n log n).
            force = (k * k * self.mass) / dist
            return force * dx / dist, force * dy / dist

        fx = fy = 0.0
        assert self.children is not None
        for child in self.children:
            cfx, cfy = child.repulsive_force(x, y, theta, k)
            fx += cfx
            fy += cfy
        return fx, fy


def force_directed_layout(
    node_ids: list[str],
    edges: list[tuple[str, str]],
    iterations: int = 50,
    width: float = 800.0,
    height: float = 600.0,
    theta: float = 0.8,
    seed: int | None = 0,
) -> dict[str, tuple[float, float]]:
    if not node_ids:
        return {}
    rng = random.Random(seed)
    positions = {n: (rng.uniform(0, width), rng.uniform(0, height)) for n in node_ids}
    k = math.sqrt((width * height) / max(len(node_ids), 1))
    valid_edges = [(s, t) for s, t in edges if s in positions and t in positions]

    for it in range(iterations):
        tree = _QuadTreeNode(-width, -height, 2 * width, 2 * height)
        for n in node_ids:
            tree.insert((n, *positions[n]))

        disp = {n: [0.0, 0.0] for n in node_ids}
        for n in node_ids:
            x, y = positions[n]
            fx, fy = tree.repulsive_force(x, y, theta, k)
            disp[n][0] += fx
            disp[n][1] += fy

        for source, target in valid_edges:
            x1, y1 = positions[source]
            x2, y2 = positions[target]
            dx, dy = x1 - x2, y1 - y2
            dist = math.hypot(dx, dy) or 0.01
            force = (dist * dist) / k
            fx, fy = force * dx / dist, force * dy / dist
            disp[source][0] -= fx
            disp[source][1] -= fy
            disp[target][0] += fx
            disp[target][1] += fy

        temperature = (width / 10) * (1 - it / iterations)
        for n in node_ids:
            dx, dy = disp[n]
            dist = math.hypot(dx, dy) or 0.01
            limited = min(dist, temperature)
            x, y = positions[n]
            x = min(width, max(0.0, x + dx / dist * limited))
            y = min(height, max(0.0, y + dy / dist * limited))
            positions[n] = (x, y)

    return positions


# ---------------------------------------------------------------------------
# Incremental re-layout: skip recomputation when the graph hasn't changed
# ---------------------------------------------------------------------------

_layout_cache: dict[str, tuple[str, dict]] = {}


def _content_hash(nodes: list[dict], edges: list[dict]) -> str:
    payload = json.dumps(
        {
            "nodes": sorted(n["id"] for n in nodes),
            "edges": sorted((e["source"], e["target"], e.get("relation", "")) for e in edges),
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cached_layout(graph_id: str, nodes: list[dict], edges: list[dict], hierarchical: bool = True) -> dict:
    """Reuses the previous layout unchanged if the node/edge set's content
    hash matches the cached one, so re-rendering a diagram whose underlying
    data hasn't changed doesn't reshuffle every node's position."""
    content_hash = _content_hash(nodes, edges)
    cached = _layout_cache.get(graph_id)
    if cached is not None and cached[0] == content_hash:
        return cached[1]

    node_ids = [n["id"] for n in nodes]
    edge_pairs = [(e["source"], e["target"]) for e in edges]
    layout_fn = sugiyama_layout if hierarchical else force_directed_layout
    positions = layout_fn(node_ids, edge_pairs)

    _layout_cache[graph_id] = (content_hash, positions)
    return positions


# ---------------------------------------------------------------------------
# Mermaid rendering + round-trip syntax validator
# ---------------------------------------------------------------------------

_EDGE_RE = re.compile(r"^(\w+)\s+-->(?:\|[^|]*\|)?\s+(\w+)$")
_NODE_DECL_RE = re.compile(r'^(\w+)\["(.*)"\]$')
_HEADER_RE = re.compile(r"^flowchart\s+(TD|LR|BT|RL)$")


def _safe_mermaid_id(node_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", node_id) or "n"


def to_mermaid(nodes: list[dict], edges: list[dict], direction: str = "TD") -> str:
    id_map = {n["id"]: _safe_mermaid_id(n["id"]) for n in nodes}
    lines = [f"flowchart {direction}"]
    for n in nodes:
        label = str(n.get("label", n["id"])).replace('"', "'")
        lines.append(f'    {id_map[n["id"]]}["{label}"]')
    for e in edges:
        if e["source"] not in id_map or e["target"] not in id_map:
            continue
        relation = e.get("relation", "")
        arrow = f"-->|{relation}|" if relation else "-->"
        lines.append(f'    {id_map[e["source"]]} {arrow} {id_map[e["target"]]}')
    return "\n".join(lines)


def validate_mermaid(text: str) -> tuple[bool, list[str]]:
    """Round-trip syntax check: every node id referenced by an edge line
    must have been declared by a preceding node-declaration line, and the
    diagram must open with a valid flowchart header. Catches malformed
    generated/edited diagram text before it reaches the frontend renderer.
    """
    errors: list[str] = []
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    if not lines or not _HEADER_RE.match(lines[0]):
        return False, ["missing or invalid 'flowchart <TD|LR|BT|RL>' header"]

    declared: set[str] = set()
    for line in lines[1:]:
        decl = _NODE_DECL_RE.match(line)
        if decl:
            declared.add(decl.group(1))
            continue
        edge = _EDGE_RE.match(line)
        if edge:
            for node_id in edge.groups():
                if node_id not in declared:
                    errors.append(f"edge references undeclared node '{node_id}'")
        else:
            errors.append(f"unparseable line: {line!r}")
    return len(errors) == 0, errors
