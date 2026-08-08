from app.services import learning


def test_record_and_retrieve_correction():
    learning.record_correction("reporting", "Role X", "Insurance-Test", "original text", "corrected text")
    corrections = learning.corrections_for("reporting", "Insurance-Test")
    assert len(corrections) == 1
    assert corrections[0].corrected_output == "corrected text"


def test_corrections_scoped_by_archetype_and_industry():
    learning.record_correction("compliance", "Role Y", "Banking-Test", "a", "b")
    assert learning.corrections_for("compliance", "Some-Other-Industry") == []
    assert learning.corrections_for("nonexistent_archetype", "Banking-Test") == []


def test_corrections_for_respects_limit():
    for i in range(5):
        learning.record_correction("analyst", "Role Z", "Retail-Test", f"orig-{i}", f"corrected-{i}")
    assert len(learning.corrections_for("analyst", "Retail-Test", limit=2)) == 2


def test_stats_counts_by_archetype():
    learning.record_correction("quality", "Role Q", "Test-Industry", "a", "b")
    stats = learning.stats()
    assert stats["total_corrections"] >= 1
    assert stats["by_archetype"].get("quality", 0) >= 1
