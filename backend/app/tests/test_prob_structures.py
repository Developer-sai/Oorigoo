from app.services.prob_structures import BloomFilter, MinHasher, dedup_near_duplicates


def test_bloom_filter_no_false_negatives():
    bf = BloomFilter(size=1024, num_hashes=3)
    items = [f"item-{i}" for i in range(50)]
    for item in items:
        bf.add(item)
    assert all(item in bf for item in items)


def test_bloom_filter_probably_rejects_unadded_item():
    bf = BloomFilter(size=4096, num_hashes=4)
    bf.add("present")
    assert "definitely-not-added" not in bf


def test_minhash_identical_text_has_similarity_one():
    hasher = MinHasher(num_perm=16)
    sig_a = hasher.signature("the quick brown fox jumps over the lazy dog")
    sig_b = hasher.signature("the quick brown fox jumps over the lazy dog")
    assert MinHasher.estimate_similarity(sig_a, sig_b) == 1.0


def test_minhash_unrelated_text_has_low_similarity():
    hasher = MinHasher(num_perm=32)
    sig_a = hasher.signature("quarterly revenue growth forecast for the sales team")
    sig_b = hasher.signature("kubernetes deployment pipeline configuration for staging")
    assert MinHasher.estimate_similarity(sig_a, sig_b) < 0.3


def test_dedup_near_duplicates_keeps_first_occurrence_order():
    items = ["Review pull requests from teammates daily", "Unrelated item", "Review pull requests from teammates"]
    deduped = dedup_near_duplicates(items, threshold=0.7)
    assert deduped == ["Review pull requests from teammates daily", "Unrelated item"]


def test_dedup_near_duplicates_drops_empty_strings():
    assert dedup_near_duplicates(["", "  ", "real item"], threshold=0.7) == ["real item"]
