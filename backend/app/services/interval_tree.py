"""A simple augmented-BST interval tree for O(log n + k) range/overlap
queries, where a sorted-list linear scan would be O(n). Two current uses:
governance.py (which compliance policies are valid at a given timestamp)
and iac_generator.py (which security-group port ranges overlap).

Small, self-balancing is not implemented (a treap/AVL variant would keep
worst case O(log n) under adversarial insert order) -- for Oorigoo's scale
(hundreds to low thousands of policies/rules per org) a plain BST augmented
with a subtree max-end is the right complexity/simplicity trade.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class _Node:
    low: float
    high: float
    value: object
    max_end: float
    left: Optional["_Node"] = None
    right: Optional["_Node"] = None


class IntervalTree:
    def __init__(self) -> None:
        self._root: Optional[_Node] = None

    def insert(self, low: float, high: float, value: object) -> None:
        self._root = self._insert(self._root, low, high, value)

    def _insert(self, node: Optional[_Node], low: float, high: float, value: object) -> _Node:
        if node is None:
            return _Node(low=low, high=high, value=value, max_end=high)
        if low < node.low:
            node.left = self._insert(node.left, low, high, value)
        else:
            node.right = self._insert(node.right, low, high, value)
        node.max_end = max(node.max_end, high)
        return node

    def query_point(self, point: float) -> list[object]:
        """All intervals containing `point` -- e.g. "which policies are
        effective at this timestamp"."""
        results: list[object] = []
        self._query_point(self._root, point, results)
        return results

    def _query_point(self, node: Optional[_Node], point: float, results: list[object]) -> None:
        if node is None or point > node.max_end:
            return
        if node.left is not None:
            self._query_point(node.left, point, results)
        if node.low <= point <= node.high:
            results.append(node.value)
        if point >= node.low and node.right is not None:
            self._query_point(node.right, point, results)

    def query_overlap(self, low: float, high: float) -> list[object]:
        """All intervals that overlap [low, high] -- e.g. "which security
        group port ranges overlap this new rule's range"."""
        results: list[object] = []
        self._query_overlap(self._root, low, high, results)
        return results

    def _query_overlap(self, node: Optional[_Node], low: float, high: float, results: list[object]) -> None:
        if node is None or low > node.max_end:
            return
        if node.left is not None:
            self._query_overlap(node.left, low, high, results)
        if node.low <= high and node.high >= low:
            results.append(node.value)
        if node.right is not None:
            self._query_overlap(node.right, low, high, results)
