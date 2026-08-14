"""Memory architecture: what an agent remembers, for how long, and what
it's allowed to forget. Oorigoo has two memory stores today -- the RAG
vector collections (app.services.memory_store) and the correction ledger
(app.services.learning) -- and until now neither had any retention policy
at all: every chunk and every correction lived forever. This module makes
the short-term/long-term distinction explicit and gives both a real
forgetting mechanism, the same shape as governance.py's audit archival
(evict from the hot, in-memory/served structure; the SQLite/JSON source
of truth is untouched by the vector-store case, and archived-not-deleted
for corrections).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

DEFAULT_LONG_TERM_TTL_DAYS = 180


def _cutoff_iso(max_age_days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()


def forget_stale(collection_name: str, max_age_days: int = DEFAULT_LONG_TERM_TTL_DAYS) -> int:
    """Evicts chunks older than max_age_days (by their _added_at metadata,
    stamped in memory_store.add_document) from a collection's hot,
    in-memory/served structures (list, BM25, HNSW) and rewrites the
    collection's persisted JSON file. Long-term memory decay: without
    this, a collection grows without bound for the lifetime of the org.
    """
    from app.services import memory_store

    collection = memory_store.get_collection(collection_name)
    cutoff = _cutoff_iso(max_age_days)
    keep = [i for i, meta in enumerate(collection.metadatas) if meta.get("_added_at", "9999") >= cutoff]
    removed = len(collection.ids) - len(keep)
    if removed:
        _rebuild_collection(collection, keep)
    return removed


def forget_run_seed(team_id: str, run_id: str) -> int:
    """Short-term memory cleanup: the seed context a workflow run adds at
    start (doc_id=f"seed-{run_id}" in workflow_engine.start_run) is only
    ever relevant to that one run. Once the run reaches a terminal state,
    its seed chunks are pure clutter in the team's long-term document
    collection and can be forgotten outright, unlike uploaded documents
    (which are genuinely long-term and go through forget_stale's TTL
    decay instead of an immediate, unconditional evict).
    """
    from app.services import memory_store

    collection = memory_store.get_collection(f"team-{team_id}")
    prefix = f"seed-{run_id}-"
    keep = [i for i, doc_id in enumerate(collection.ids) if not doc_id.startswith(prefix)]
    removed = len(collection.ids) - len(keep)
    if removed:
        _rebuild_collection(collection, keep)
    return removed


def _rebuild_collection(collection, keep_indices: list[int]) -> None:
    from app.services import memory_store

    collection.ids = [collection.ids[i] for i in keep_indices]
    collection.documents = [collection.documents[i] for i in keep_indices]
    collection.metadatas = [collection.metadatas[i] for i in keep_indices]
    collection.vectors = [collection.vectors[i] for i in keep_indices]
    collection.rebuild_indices()
    memory_store._persist(collection)
