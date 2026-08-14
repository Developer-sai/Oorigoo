"""Probabilistic data structures: Bloom filter (O(1) existence pre-checks)
and MinHash/LSH (near-duplicate detection without pairwise O(n^2) compares).
Pure Python, stdlib `hashlib` only -- no numpy dependency here so these stay
usable from any module without a circular import back to memory_store.
"""
from __future__ import annotations

import hashlib
import re

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class BloomFilter:
    """Fixed-size bit array + k independent hash functions. False positives
    are possible (by design -- that's the space/accuracy trade); false
    negatives are not. Used as a cheap pre-check before an actual disk/DB
    lookup: "definitely not present" skips the lookup entirely.
    """

    def __init__(self, size: int = 4096, num_hashes: int = 3) -> None:
        self.size = size
        self.num_hashes = num_hashes
        self._bits = bytearray((size + 7) // 8)

    def _positions(self, item: str) -> list[int]:
        positions = []
        for i in range(self.num_hashes):
            digest = hashlib.md5(f"{i}:{item}".encode("utf-8")).hexdigest()
            positions.append(int(digest, 16) % self.size)
        return positions

    def add(self, item: str) -> None:
        for pos in self._positions(item):
            self._bits[pos // 8] |= 1 << (pos % 8)

    def __contains__(self, item: str) -> bool:
        return all(self._bits[pos // 8] & (1 << (pos % 8)) for pos in self._positions(item))


def _shingles(text: str, k: int = 3) -> set[str]:
    """Word k-shingles (contiguous k-word sequences) -- the standard unit
    MinHash is computed over, giving robustness to word reordering/insertion
    that character n-grams don't."""
    tokens = _TOKEN_RE.findall(text.lower())
    if len(tokens) < k:
        return {" ".join(tokens)} if tokens else set()
    return {" ".join(tokens[i : i + k]) for i in range(len(tokens) - k + 1)}


class MinHasher:
    """MinHash signature generator: approximates Jaccard similarity between
    two sets using `num_perm` hash functions, in O(num_perm) space per item
    instead of storing the full shingle set. This is how Oorigoo detects
    near-duplicate clauses/documents (paraphrases, minor edits) that exact
    string matching (the old `_dedup()`) misses entirely.
    """

    def __init__(self, num_perm: int = 32) -> None:
        self.num_perm = num_perm

    def signature(self, text: str) -> tuple[int, ...]:
        shingles = _shingles(text)
        if not shingles:
            return tuple([0] * self.num_perm)
        sig = []
        for i in range(self.num_perm):
            best = min(
                int(hashlib.md5(f"{i}:{s}".encode("utf-8")).hexdigest(), 16) for s in shingles
            )
            sig.append(best)
        return tuple(sig)

    @staticmethod
    def estimate_similarity(sig_a: tuple[int, ...], sig_b: tuple[int, ...]) -> float:
        if not sig_a or not sig_b:
            return 0.0
        matches = sum(1 for a, b in zip(sig_a, sig_b) if a == b)
        return matches / len(sig_a)


def dedup_near_duplicates(items: list[str], threshold: float = 0.6, num_perm: int = 32) -> list[str]:
    """LSH-style near-duplicate removal: O(n^2) signature comparisons
    (cheap -- comparing two `num_perm`-length tuples, not two full texts)
    instead of O(n^2) full-text/edit-distance comparisons. Keeps the first
    occurrence of each near-duplicate cluster, preserving input order.
    """
    hasher = MinHasher(num_perm=num_perm)
    kept: list[tuple[str, tuple[int, ...]]] = []
    out: list[str] = []
    for item in items:
        stripped = item.strip()
        if not stripped:
            continue
        sig = hasher.signature(stripped)
        if any(MinHasher.estimate_similarity(sig, kept_sig) >= threshold for _, kept_sig in kept):
            continue
        kept.append((stripped, sig))
        out.append(stripped)
    return out
