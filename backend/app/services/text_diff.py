"""Diff algorithms used for "perfect documents" and structured IaC previews:

- Myers diff (O(ND)) for line-level diffing + a 3-way merge built on top of
  it, so a governance "Modify" edit can be applied as a surgical patch
  instead of a full-document replace.
- Levenshtein edit distance for near-duplicate clause detection.
- Zhang-Shasha tree edit distance -- the structured generalization of Myers
  diff -- for a Terraform-`plan`-style add/change/destroy preview over an
  IaC AST instead of diffing generated text line-by-line.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Myers diff + 3-way merge
# ---------------------------------------------------------------------------

def myers_diff(a: Sequence[str], b: Sequence[str]) -> list[tuple[str, str]]:
    """Returns a list of (op, line) with op in {"equal", "delete", "insert"}.
    Classic Myers O(ND) shortest-edit-script algorithm via the diagonal
    edit-graph formulation.
    """
    n, m = len(a), len(b)
    max_d = n + m
    v = {1: 0}
    trace: list[dict[int, int]] = []

    for d in range(max_d + 1):
        trace.append(dict(v))
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v.get(k - 1, 0) < v.get(k + 1, 0)):
                x = v.get(k + 1, 0)
            else:
                x = v.get(k - 1, 0) + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[k] = x
            if x >= n and y >= m:
                return _backtrack(a, b, trace, d)
    return [("equal", line) for line in a]  # a == b


def _backtrack(a: Sequence[str], b: Sequence[str], trace: list[dict[int, int]], d: int) -> list[tuple[str, str]]:
    x, y = len(a), len(b)
    ops: list[tuple[str, str]] = []
    for depth in range(d, 0, -1):
        v = trace[depth]
        k = x - y
        if k == -depth or (k != depth and v.get(k - 1, 0) < v.get(k + 1, 0)):
            prev_k = k + 1
        else:
            prev_k = k - 1
        prev_x = v.get(prev_k, 0)
        prev_y = prev_x - prev_k

        while x > prev_x and y > prev_y:
            ops.append(("equal", a[x - 1]))
            x, y = x - 1, y - 1
        if x == prev_x:
            ops.append(("insert", b[y - 1]))
            y -= 1
        else:
            ops.append(("delete", a[x - 1]))
            x -= 1
    while x > 0 and y > 0:
        ops.append(("equal", a[x - 1]))
        x, y = x - 1, y - 1
    ops.reverse()
    return ops


def three_way_merge(base: Sequence[str], ours: Sequence[str], theirs: Sequence[str]) -> tuple[list[str], list[str]]:
    """Line-based 3-way merge: diff base->ours and base->theirs, then take
    non-conflicting changes from both. Returns (merged_lines, conflicts)
    where `conflicts` lists lines both sides changed differently -- surfaced
    to a human reviewer rather than silently picking a side.
    """
    ours_ops = myers_diff(base, ours)
    theirs_ops = myers_diff(base, theirs)

    ours_inserts_after: dict[int, list[str]] = {}
    ours_deleted: set[int] = set()
    _collect(base, ours_ops, ours_inserts_after, ours_deleted)

    theirs_inserts_after: dict[int, list[str]] = {}
    theirs_deleted: set[int] = set()
    _collect(base, theirs_ops, theirs_inserts_after, theirs_deleted)

    merged: list[str] = []
    conflicts: list[str] = []
    for i, line in enumerate(base):
        del_ours, del_theirs = i in ours_deleted, i in theirs_deleted
        if del_ours and del_theirs:
            pass  # both deleted -- agree, drop it
        elif del_ours or del_theirs:
            # One side deleted, the other kept (possibly unchanged) -- honor the deletion.
            pass
        else:
            merged.append(line)

        ins_ours = ours_inserts_after.get(i, [])
        ins_theirs = theirs_inserts_after.get(i, [])
        if ins_ours and ins_theirs and ins_ours != ins_theirs:
            conflicts.append(f"line {i}: ours inserted {ins_ours!r}, theirs inserted {ins_theirs!r}")
            merged.extend(ins_ours)
            merged.extend(ins_theirs)
        else:
            merged.extend(ins_ours or ins_theirs)

    return merged, conflicts


def _collect(base: Sequence[str], ops: list[tuple[str, str]], inserts_after: dict[int, list[str]], deleted: set[int]) -> None:
    base_idx = -1
    for op, line in ops:
        if op == "equal":
            base_idx += 1
        elif op == "delete":
            base_idx += 1
            deleted.add(base_idx)
        else:  # insert
            inserts_after.setdefault(base_idx, []).append(line)


# ---------------------------------------------------------------------------
# Levenshtein edit distance
# ---------------------------------------------------------------------------

def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


# ---------------------------------------------------------------------------
# Zhang-Shasha tree edit distance -- structured diff for IaC ASTs
# ---------------------------------------------------------------------------

@dataclass
class TreeNode:
    label: str
    children: list[TreeNode] = field(default_factory=list)


def _postorder(root: TreeNode) -> list[TreeNode]:
    order: list[TreeNode] = []

    def visit(node: TreeNode) -> None:
        for child in node.children:
            visit(child)
        order.append(node)

    visit(root)
    return order


def _leftmost_descendants(postorder: list[TreeNode]) -> list[int]:
    """For each node (by postorder index), the postorder index of its
    leftmost leaf descendant -- the standard Zhang-Shasha `l()` function."""
    index_of = {id(node): i for i, node in enumerate(postorder)}
    l = [0] * len(postorder)

    def leftmost(node: TreeNode) -> TreeNode:
        return leftmost(node.children[0]) if node.children else node

    for i, node in enumerate(postorder):
        l[i] = index_of[id(leftmost(node))]
    return l


def _keyroots(l: list[int]) -> list[int]:
    seen: dict[int, int] = {}
    for i, li in enumerate(l):
        seen[li] = i  # last (highest index) node with this leftmost-leaf wins
    return sorted(seen.values())


def tree_edit_distance(tree_a: TreeNode, tree_b: TreeNode) -> int:
    """Zhang-Shasha (1989) tree edit distance: minimum-cost sequence of
    node inserts/deletes/relabels to transform tree_a into tree_b. Unit
    cost for every operation. O(n*m*min(depth,leaves)) in the worst case,
    fine for IaC ASTs of the size Oorigoo generates (tens to low
    hundreds of resource nodes).
    """
    post_a, post_b = _postorder(tree_a), _postorder(tree_b)
    l_a, l_b = _leftmost_descendants(post_a), _leftmost_descendants(post_b)
    kr_a, kr_b = _keyroots(l_a), _keyroots(l_b)

    n, m = len(post_a), len(post_b)
    treedist = [[0] * (m + 1) for _ in range(n + 1)]

    def compute(i: int, j: int) -> None:
        forest_dist = [[0] * (j - l_b[j - 1] + 2) for _ in range(i - l_a[i - 1] + 2)]
        li, lj = l_a[i - 1], l_b[j - 1]

        for x in range(li, i + 1):
            forest_dist[x - li][0] = forest_dist[x - li - 1][0] + 1 if x > li else 0
        for y in range(lj, j + 1):
            forest_dist[0][y - lj] = forest_dist[0][y - lj - 1] + 1 if y > lj else 0

        for x in range(li + 1, i + 1):
            for y in range(lj + 1, j + 1):
                x_is_root_forest = l_a[x - 1] == li
                y_is_root_forest = l_b[y - 1] == lj
                del_cost = forest_dist[x - 1 - li][y - lj] + 1
                ins_cost = forest_dist[x - li][y - 1 - lj] + 1
                if x_is_root_forest and y_is_root_forest:
                    relabel_cost = forest_dist[x - 1 - li][y - 1 - lj] + (
                        0 if post_a[x - 1].label == post_b[y - 1].label else 1
                    )
                    forest_dist[x - li][y - lj] = min(del_cost, ins_cost, relabel_cost)
                    treedist[x][y] = forest_dist[x - li][y - lj]
                else:
                    tree_cost = treedist[x][y]
                    forest_dist[x - li][y - lj] = min(del_cost, ins_cost, forest_dist[x - 1 - li][y - 1 - lj] + tree_cost)

    for i in kr_a:
        for j in kr_b:
            compute(i + 1, j + 1)

    return treedist[n][m]
