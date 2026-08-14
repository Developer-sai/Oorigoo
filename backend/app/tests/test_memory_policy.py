from datetime import datetime, timedelta, timezone

from app.services import memory_policy, memory_store


def test_forget_stale_evicts_only_old_chunks():
    collection_name = "policy-test-collection"
    memory_store.add_document(collection_name, "old-doc", "This is an old document about legacy systems.")
    collection = memory_store.get_collection(collection_name)
    old_cutoff = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    for meta in collection.metadatas:
        meta["_added_at"] = old_cutoff

    memory_store.add_document(collection_name, "new-doc", "This is a fresh document about current systems.")

    removed = memory_policy.forget_stale(collection_name, max_age_days=180)
    assert removed >= 1
    remaining_ids = memory_store.get_collection(collection_name).ids
    assert not any(i.startswith("old-doc") for i in remaining_ids)
    assert any(i.startswith("new-doc") for i in remaining_ids)


def test_forget_stale_keeps_recent_chunks():
    collection_name = "policy-test-recent"
    memory_store.add_document(collection_name, "recent-doc", "Recently added content.")
    removed = memory_policy.forget_stale(collection_name, max_age_days=180)
    assert removed == 0
    assert memory_store.get_collection(collection_name).ids


def test_forget_run_seed_removes_only_seed_chunks():
    team_id = "policy-team-1"
    collection_name = f"team-{team_id}"
    memory_store.add_document(collection_name, "seed-run-abc", "Seed context for this specific run.")
    memory_store.add_document(collection_name, "permanent-doc", "A permanent uploaded document.")

    removed = memory_policy.forget_run_seed(team_id, "run-abc")
    assert removed >= 1
    remaining_ids = memory_store.get_collection(collection_name).ids
    assert not any(i.startswith("seed-run-abc") for i in remaining_ids)
    assert any(i.startswith("permanent-doc") for i in remaining_ids)


def test_forget_run_seed_no_op_for_unknown_run():
    team_id = "policy-team-2"
    collection_name = f"team-{team_id}"
    memory_store.add_document(collection_name, "permanent-doc", "Stays forever.")
    removed = memory_policy.forget_run_seed(team_id, "run-that-never-existed")
    assert removed == 0
