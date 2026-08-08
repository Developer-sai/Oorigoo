"""Enterprise Knowledge Memory: a local, offline, pure-Python vector store.

Implements RAG (embed -> persist -> cosine-similarity retrieve) without any
native/compiled dependency, so it installs and runs anywhere Python does --
no C++ build tools, no model downloads, no third-party licensing exposure.
Uses a deterministic hashing-based embedding. Swap in a real embedding
model later by replacing HashingEmbeddingFunction if higher recall is
needed; the store/query interface below would not need to change.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

import numpy as np

from app.core import config

_DIM = 256
_TOKEN_RE = re.compile(r"[a-z0-9]+")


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


@dataclass
class _Collection:
    name: str
    ids: list[str] = field(default_factory=list)
    documents: list[str] = field(default_factory=list)
    metadatas: list[dict] = field(default_factory=list)
    vectors: list[np.ndarray] = field(default_factory=list)

    def count(self) -> int:
        return len(self.ids)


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
    for i, chunk in enumerate(chunks):
        chunk_id = f"{doc_id}-{i}"
        vector = _embedder.embed(chunk)
        if chunk_id in existing:
            idx = collection.ids.index(chunk_id)
            collection.documents[idx] = chunk
            collection.metadatas[idx] = metadata or {}
            collection.vectors[idx] = vector
        else:
            collection.ids.append(chunk_id)
            collection.documents.append(chunk)
            collection.metadatas.append(metadata or {})
            collection.vectors.append(vector)
    _persist(collection)


def query(collection_name: str, query_text: str, n_results: int = 4) -> list[str]:
    collection = get_collection(collection_name)
    if collection.count() == 0:
        return []
    query_vector = _embedder.embed(query_text)
    scores = [float(np.dot(query_vector, v)) for v in collection.vectors]
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    return [collection.documents[i] for i in ranked[:n_results]]


def _chunk(text: str, size: int = 800) -> list[str]:
    text = text.strip()
    if not text:
        return []
    return [text[i : i + size] for i in range(0, len(text), size)] or [text]
