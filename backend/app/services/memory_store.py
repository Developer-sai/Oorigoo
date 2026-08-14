"""Enterprise Knowledge Memory: a local, offline, pure-Python vector store.

Implements hybrid RAG retrieval without any native/compiled dependency, so
it installs and runs anywhere Python does -- no C++ build tools, no model
downloads, no third-party licensing exposure. Uses a deterministic
hashing-based embedding; swap in a real embedding model later by replacing
HashingEmbeddingFunction if higher recall is needed, the store/query
interface below would not need to change.

── CS techniques applied ───────────────────────────────────────────────────
1. Sentence-boundary chunking: text is packed into ~`size`-char chunks
   without ever splitting mid-sentence (the old chunker sliced at a fixed
   character offset regardless of word/sentence boundaries).
2. BM25 (Okapi) inverted index: exact-term relevance (employee IDs, policy
   numbers, specific phrasing) that a bag-of-words embedding alone misses.
3. HNSW-style approximate nearest-neighbor search (a single-layer
   navigable-small-world graph -- the core greedy-search idea behind HNSW,
   without its multi-layer hierarchy, which only pays for itself at a much
   larger scale than a per-org collection here) for collections above
   `_ANN_THRESHOLD`; exact brute-force cosine search below that, since an
   approximate index has no accuracy benefit and only overhead at small n.
4. Reciprocal Rank Fusion (RRF): combines the BM25 ranking and the vector
   ranking into one result list, so a query needs to win on *either*
   lexical match or semantic similarity, not both.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field

import numpy as np

from app.core import config

_DIM = 256
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_ANN_THRESHOLD = 100  # below this, exact brute-force search beats ANN overhead


class HashingEmbeddingFunction:
    """Deterministic bag-of-words hashing embedding. No network, no weights."""

    def embed(self, text: str) -> np.ndarray:
        vector = np.zeros(_DIM, dtype=np.float32)
        for token in _TOKEN_RE.findall(text.lower()):
            index = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16) % _DIM
            vector[index] += 1.0
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector /= norm
        return vector


_embedder = HashingEmbeddingFunction()


# ---------------------------------------------------------------------------
# BM25 (Okapi) inverted index
# ---------------------------------------------------------------------------

class BM25Index:
    """Standard Okapi BM25 with the conventional k1=1.5, b=0.75 defaults.
    Incrementally maintained (add() can both insert and update a doc_id)
    so the vector store's add_document() stays O(chunk) per call instead
    of requiring a full-collection rebuild on every write.
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._doc_freq: dict[str, int] = {}
        self._doc_terms: dict[str, dict[str, int]] = {}
        self._doc_len: dict[str, int] = {}

    def add(self, doc_id: str, text: str) -> None:
        if doc_id in self._doc_terms:
            for term in self._doc_terms[doc_id]:
                self._doc_freq[term] -= 1
                if self._doc_freq[term] <= 0:
                    del self._doc_freq[term]
        terms = _TOKEN_RE.findall(text.lower())
        counts: dict[str, int] = {}
        for term in terms:
            counts[term] = counts.get(term, 0) + 1
        self._doc_terms[doc_id] = counts
        self._doc_len[doc_id] = len(terms)
        for term in counts:
            self._doc_freq[term] = self._doc_freq.get(term, 0) + 1

    def _avg_len(self) -> float:
        return (sum(self._doc_len.values()) / len(self._doc_len)) if self._doc_len else 0.0

    def _score(self, doc_id: str, query_terms: list[str]) -> float:
        counts = self._doc_terms.get(doc_id, {})
        length = self._doc_len.get(doc_id, 0)
        avg_len = self._avg_len() or 1.0
        n_docs = len(self._doc_terms)
        total = 0.0
        for term in query_terms:
            df = self._doc_freq.get(term, 0)
            if df == 0:
                continue
            idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
            tf = counts.get(term, 0)
            denom = tf + self.k1 * (1 - self.b + self.b * length / avg_len)
            total += idf * (tf * (self.k1 + 1)) / (denom or 1.0)
        return total

    def query(self, query_text: str, top_k: int) -> list[str]:
        query_terms = _TOKEN_RE.findall(query_text.lower())
        if not query_terms:
            return []
        scored = [(doc_id, self._score(doc_id, query_terms)) for doc_id in self._doc_terms]
        ranked = sorted(scored, key=lambda kv: -kv[1])
        return [doc_id for doc_id, score in ranked[:top_k] if score > 0]


# ---------------------------------------------------------------------------
# HNSW-style approximate nearest neighbor index (single-layer NSW graph)
# ---------------------------------------------------------------------------

class HNSWIndex:
    """Single-layer navigable-small-world graph: each inserted vector links
    to its `m` nearest neighbors among previously-inserted vectors, found by
    greedy beam search from the entry point rather than a full scan. Search
    performs the same greedy beam expansion. This is HNSW's core mechanism
    without the multi-layer hierarchy -- appropriate at Oorigoo's per-
    collection scale (thousands, not millions, of chunks).
    """

    def __init__(self, m: int = 8, ef: int = 32) -> None:
        self.m = m
        self.ef = ef
        self._vectors: dict[str, np.ndarray] = {}
        self._neighbors: dict[str, list[str]] = {}
        self._entry_point: str | None = None

    def _distance(self, a: np.ndarray, b: np.ndarray) -> float:
        return 1.0 - float(np.dot(a, b))

    def add(self, node_id: str, vector: np.ndarray) -> None:
        self._vectors[node_id] = vector
        self._neighbors.setdefault(node_id, [])
        if self._entry_point is None:
            self._entry_point = node_id
            return
        candidates = self._search_layer(vector, max(self.ef, self.m))
        nearest = sorted(candidates, key=lambda n: self._distance(vector, self._vectors[n]))[: self.m]
        for neighbor in nearest:
            self._neighbors[node_id].append(neighbor)
            self._neighbors[neighbor].append(node_id)
            if len(self._neighbors[neighbor]) > self.m * 2:
                self._neighbors[neighbor] = sorted(
                    self._neighbors[neighbor],
                    key=lambda n: self._distance(self._vectors[neighbor], self._vectors[n]),
                )[: self.m * 2]

    def _search_layer(self, query: np.ndarray, ef: int) -> list[str]:
        if self._entry_point is None:
            return []
        visited = {self._entry_point}
        frontier = [self._entry_point]
        result = [self._entry_point]
        expanded = True
        while expanded:
            expanded = False
            for node in frontier:
                for neighbor in self._neighbors.get(node, []):
                    if neighbor in visited:
                        continue
                    visited.add(neighbor)
                    result.append(neighbor)
                    expanded = True
            result = sorted(result, key=lambda n: self._distance(query, self._vectors[n]))[:ef]
            frontier = result
        return result

    def search(self, query: np.ndarray, k: int) -> list[str]:
        candidates = self._search_layer(query, max(k, self.ef))
        return sorted(candidates, key=lambda n: self._distance(query, self._vectors[n]))[:k]


# ---------------------------------------------------------------------------
# Reciprocal Rank Fusion
# ---------------------------------------------------------------------------

def reciprocal_rank_fusion(rank_lists: list[list[str]], k: int = 60) -> list[str]:
    """Score(d) = sum over lists of 1 / (k + rank_in_that_list). A doc_id
    that ranks well in *either* the BM25 or the vector list scores highly;
    one that ranks well in both scores highest of all."""
    scores: dict[str, float] = {}
    for ranked in rank_lists:
        for rank, doc_id in enumerate(ranked):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return [doc_id for doc_id, _ in sorted(scores.items(), key=lambda kv: -kv[1])]


# ---------------------------------------------------------------------------
# Collection storage
# ---------------------------------------------------------------------------

@dataclass
class _Collection:
    name: str
    ids: list[str] = field(default_factory=list)
    documents: list[str] = field(default_factory=list)
    metadatas: list[dict] = field(default_factory=list)
    vectors: list[np.ndarray] = field(default_factory=list)
    bm25: BM25Index = field(default_factory=BM25Index)
    ann: HNSWIndex = field(default_factory=HNSWIndex)

    def count(self) -> int:
        return len(self.ids)

    def rebuild_indices(self) -> None:
        self.bm25 = BM25Index()
        self.ann = HNSWIndex()
        for doc_id, text, vector in zip(self.ids, self.documents, self.vectors):
            self.bm25.add(doc_id, text)
            self.ann.add(doc_id, vector)


_collections: dict[str, _Collection] = {}


def _path_for(name: str):
    return config.VECTOR_DIR / f"{name}.json"


def get_collection(name: str) -> _Collection:
    if name in _collections:
        return _collections[name]

    collection = _Collection(name=name)
    path = _path_for(name)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        collection.ids = data["ids"]
        collection.documents = data["documents"]
        collection.metadatas = data["metadatas"]
        collection.vectors = [np.array(v, dtype=np.float32) for v in data["vectors"]]
        collection.rebuild_indices()
    _collections[name] = collection
    return collection


def _persist(collection: _Collection) -> None:
    _path_for(collection.name).write_text(
        json.dumps(
            {
                "ids": collection.ids,
                "documents": collection.documents,
                "metadatas": collection.metadatas,
                "vectors": [v.tolist() for v in collection.vectors],
            }
        ),
        encoding="utf-8",
    )


def add_document(collection_name: str, doc_id: str, text: str, metadata: dict | None = None) -> None:
    collection = get_collection(collection_name)
    chunks = _chunk(text)
    existing = set(collection.ids)
    # _added_at powers app.services.memory_policy's TTL-based forgetting --
    # without a timestamp per chunk there's no way to answer "how old is
    # this" later, which is the whole basis of a decay policy.
    from app.core.utils import now_iso
    chunk_metadata = {**(metadata or {}), "_added_at": now_iso()}
    for i, chunk in enumerate(chunks):
        chunk_id = f"{doc_id}-{i}"
        vector = _embedder.embed(chunk)
        if chunk_id in existing:
            idx = collection.ids.index(chunk_id)
            collection.documents[idx] = chunk
            collection.metadatas[idx] = chunk_metadata
            collection.vectors[idx] = vector
        else:
            collection.ids.append(chunk_id)
            collection.documents.append(chunk)
            collection.metadatas.append(chunk_metadata)
            collection.vectors.append(vector)
        collection.bm25.add(chunk_id, chunk)
        collection.ann.add(chunk_id, vector)
    _persist(collection)


def query(collection_name: str, query_text: str, n_results: int = 4) -> list[str]:
    """Hybrid retrieval: BM25 (lexical) + HNSW-or-exact (semantic), merged
    with Reciprocal Rank Fusion."""
    collection = get_collection(collection_name)
    if collection.count() == 0:
        return []

    query_vector = _embedder.embed(query_text)
    fanout = max(n_results * 4, n_results)

    if collection.count() > _ANN_THRESHOLD:
        vector_ids = collection.ann.search(query_vector, k=min(fanout, collection.count()))
    else:
        scored = [(doc_id, float(np.dot(query_vector, v))) for doc_id, v in zip(collection.ids, collection.vectors)]
        vector_ids = [doc_id for doc_id, _ in sorted(scored, key=lambda kv: -kv[1])[:fanout]]

    bm25_ids = collection.bm25.query(query_text, top_k=min(fanout, collection.count()))

    fused = reciprocal_rank_fusion([bm25_ids, vector_ids]) if (bm25_ids or vector_ids) else []
    ranked_ids = (fused or vector_ids)[:n_results]

    id_to_text = dict(zip(collection.ids, collection.documents))
    return [id_to_text[i] for i in ranked_ids if i in id_to_text]


# ---------------------------------------------------------------------------
# Sentence-boundary chunking
# ---------------------------------------------------------------------------

def _chunk(text: str, size: int = 800) -> list[str]:
    """Packs sentences into ~`size`-char chunks without ever splitting mid-
    sentence. A single sentence longer than `size` is hard-sliced on its
    own (there's no smaller semantic unit to fall back to)."""
    text = text.strip()
    if not text:
        return []

    sentences = [s.strip() for s in _SENTENCE_RE.split(text) if s.strip()]
    if not sentences:
        return [text[:size]] if len(text) > size else [text]

    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > size:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(sentence[i : i + size] for i in range(0, len(sentence), size))
            continue
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) > size:
            chunks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks
