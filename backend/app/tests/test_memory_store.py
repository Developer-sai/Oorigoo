from app.services import memory_store


def test_chunk_never_splits_mid_sentence():
    text = "First sentence here. Second sentence here. " + ("Padding word. " * 100)
    chunks = memory_store._chunk(text, size=200)
    assert chunks
    for chunk in chunks:
        stripped = chunk.strip()
        # Every chunk boundary lands on a sentence boundary (ends with . ! or
        # ?), except possibly the last chunk if the tail has no terminator,
        # or a single oversized sentence that had to be hard-sliced.
        assert stripped == "" or stripped[-1] in ".!?" or len(stripped) >= 200


def test_chunk_empty_text_returns_empty_list():
    assert memory_store._chunk("") == []
    assert memory_store._chunk("   ") == []


def test_bm25_index_ranks_exact_term_match_first():
    index = memory_store.BM25Index()
    index.add("doc-1", "the quarterly revenue report for the sales team")
    index.add("doc-2", "unrelated content about kubernetes deployments")
    results = index.query("revenue report", top_k=2)
    assert results[0] == "doc-1"


def test_bm25_index_no_match_returns_empty():
    index = memory_store.BM25Index()
    index.add("doc-1", "some content here")
    assert index.query("completely absent terms xyz", top_k=5) == []


def test_hnsw_index_returns_nearest_neighbor():
    import numpy as np

    index = memory_store.HNSWIndex(m=4, ef=8)
    vectors = {
        "close": np.array([1.0, 0.0, 0.0], dtype=np.float32),
        "far": np.array([0.0, 1.0, 0.0], dtype=np.float32),
        "closer": np.array([0.9, 0.1, 0.0], dtype=np.float32),
    }
    for node_id, vec in vectors.items():
        index.add(node_id, vec)
    results = index.search(np.array([1.0, 0.0, 0.0], dtype=np.float32), k=1)
    assert results == ["close"]


def test_reciprocal_rank_fusion_rewards_agreement():
    bm25_ranked = ["a", "b", "c"]
    vector_ranked = ["b", "a", "c"]
    fused = memory_store.reciprocal_rank_fusion([bm25_ranked, vector_ranked])
    # "a" and "b" both rank in the top two of both lists -- "c" (last in both) should rank lowest.
    assert fused[-1] == "c"


def test_add_and_query_document_hybrid_retrieval():
    memory_store.add_document("test-collection-hybrid", "doc-a", "The onboarding checklist covers laptop provisioning and badge access.")
    memory_store.add_document("test-collection-hybrid", "doc-b", "Quarterly revenue grew twelve percent driven by enterprise renewals.")

    results = memory_store.query("test-collection-hybrid", "badge access provisioning", n_results=1)
    assert results
    assert "badge" in results[0].lower() or "provisioning" in results[0].lower()


def test_query_empty_collection_returns_empty():
    assert memory_store.query("collection-that-was-never-populated", "anything") == []
