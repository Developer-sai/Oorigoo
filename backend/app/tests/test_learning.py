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


def test_corrections_for_ranks_by_similarity_when_context_given():
    learning.record_correction(
        "specialist", "Role S", "Similarity-Test",
        "original about invoicing", "Always double-check invoice totals before sending to the client.",
    )
    learning.record_correction(
        "specialist", "Role S", "Similarity-Test",
        "original about scheduling", "Always confirm meeting time zones before sending a calendar invite.",
    )

    # A query about invoicing should surface the invoicing correction first,
    # even though it was recorded before (i.e. is "older" than) the scheduling one.
    ranked = learning.corrections_for("specialist", "Similarity-Test", context="client invoice totals", limit=1)
    assert len(ranked) == 1
    assert "invoice" in ranked[0].corrected_output.lower()


def test_corrections_for_falls_back_to_recency_without_context():
    learning.record_correction("root_cause", "Role R", "Recency-Test", "a1", "b1")
    learning.record_correction("root_cause", "Role R", "Recency-Test", "a2", "b2")
    recent = learning.corrections_for("root_cause", "Recency-Test", limit=1)
    assert recent[0].corrected_output == "b2"  # most recently recorded, no context supplied


def test_record_correction_distills_a_guideline_from_the_diff():
    record = learning.record_correction(
        "reporting", "Role G", "Guideline-Test",
        original="Revenue grew by an unspecified amount this quarter.",
        corrected="Revenue grew by 12% this quarter, driven by enterprise renewals.",
    )
    assert record.trigger_rule
    assert record.guideline
    assert "12%" in record.guideline or "enterprise renewals" in record.guideline


def test_record_correction_guideline_for_pure_addition():
    record = learning.record_correction(
        "reporting", "Role G", "Guideline-Addition-Test",
        original="Report complete.",
        corrected="Report complete.\nNext steps: schedule the follow-up review.",
    )
    assert "missing content" in record.trigger_rule.lower()
    assert "follow-up review" in record.guideline


def test_corrections_for_increments_times_applied():
    record = learning.record_correction("analyst", "Role T", "Applied-Test", "a", "b")
    assert record.times_applied == 0

    learning.corrections_for("analyst", "Applied-Test")
    learning.corrections_for("analyst", "Applied-Test")

    fetched = learning.corrections_for("analyst", "Applied-Test")[0]
    assert fetched.times_applied == 3


def test_get_record_by_id():
    record = learning.record_correction("quality", "Role U", "GetRecord-Test", "orig", "corrected")
    assert learning.get_record(record.id).id == record.id
    assert learning.get_record("does-not-exist") is None


def test_distill_to_skill_produces_valid_frontmatter():
    from app.services.skill_parser import validate_frontmatter

    record = learning.record_correction(
        "reporting", "Role V", "Distill-Test",
        original="Revenue grew by an unspecified amount.",
        corrected="Revenue grew by 12%, driven by enterprise renewals.",
    )
    frontmatter, body = learning.distill_to_skill(record)

    result = validate_frontmatter({
        "name": frontmatter.name, "description": frontmatter.description,
        "metadata": frontmatter.metadata,
    })
    assert result.is_valid, result.errors
    assert "12%" in body or "enterprise renewals" in body
    assert frontmatter.metadata["archetype"] == "reporting"
