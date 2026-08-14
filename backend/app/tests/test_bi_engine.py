from app.services import bi_engine

SALES_JD = """# Sales Rep

## Responsibilities
- Prospect leads
- Close deals

## KPIs
- Win rate

## Business Rules
- Discounts over 10% need manager approval
"""


def test_analyze_document_extracts_sections():
    role = bi_engine.analyze_document("sales.md", SALES_JD)
    assert role.role_title
    assert "Prospect leads" in role.responsibilities
    assert "Win rate" in role.kpis
    assert any("Discounts" in r for r in role.business_rules)


def test_analyze_document_guesses_industry():
    text = "# Claims Adjuster\n## Responsibilities\n- Review insurance claims and policyholder complaints\n"
    role = bi_engine.analyze_document("claims.md", text)
    assert role.industry == "Insurance"


def test_merge_roles_single_passthrough():
    role = bi_engine.analyze_document("sales.md", SALES_JD)
    merged = bi_engine.merge_roles([role])
    assert merged is role


def test_merge_roles_combines_and_dedupes():
    a = bi_engine.analyze_document("a.md", "# Role A\n## KPIs\n- Shared KPI\n- KPI A\n")
    b = bi_engine.analyze_document("b.md", "## KPIs\n- Shared KPI\n- KPI B\n")
    merged = bi_engine.merge_roles([a, b])

    assert merged.role_title == a.role_title
    assert "a.md" in merged.source_document and "b.md" in merged.source_document
    assert len(merged.kpis) == 3  # Shared KPI deduped, KPI A + KPI B unique
    assert "Shared KPI" in merged.kpis
    assert "KPI A" in merged.kpis
    assert "KPI B" in merged.kpis


def test_merge_roles_dedupes_near_duplicate_phrasing():
    a = bi_engine.analyze_document("a.md", "# Role A\n## Responsibilities\n- Review pull requests from teammates daily\n")
    b = bi_engine.analyze_document("b.md", "## Responsibilities\n- Review pull requests from teammates\n")
    merged = bi_engine.merge_roles([a, b])
    # MinHash/LSH near-duplicate detection collapses the near-paraphrase to one entry.
    assert len(merged.responsibilities) == 1


def test_repeat_upload_is_merkle_unchanged():
    text = "# Role X\n## Responsibilities\n- Do a thing\n"
    bi_engine.analyze_document("repeat.md", text)
    root_first = bi_engine.get_document_merkle_root("repeat.md")

    bi_engine.analyze_document("repeat.md", text)
    root_second = bi_engine.get_document_merkle_root("repeat.md")

    assert root_first == root_second
    doc = bi_engine._parse_document("repeat.md", text)
    assert bi_engine.is_document_unchanged("repeat.md", doc)


def test_partial_edit_changes_only_the_edited_section():
    text_v1 = "# Role Y\n## Responsibilities\n- Task A\n## KPIs\n- Metric A\n"
    text_v2 = "# Role Y\n## Responsibilities\n- Task A\n## KPIs\n- Metric B\n"

    doc_v1 = bi_engine._parse_document("versioned.md", text_v1)
    bi_engine.analyze_document("versioned.md", text_v1)
    doc_v2 = bi_engine._parse_document("versioned.md", text_v2)

    changed = bi_engine.get_changed_sections("versioned.md", doc_v2)
    assert len(changed) == 1
    assert changed[0].kind == "kpis"
    assert doc_v1.merkle_root != doc_v2.merkle_root


def test_document_versioning_records_a_new_snapshot_per_change():
    bi_engine.analyze_document("history.md", "# Role Z\n## Responsibilities\n- Version one\n")
    bi_engine.analyze_document("history.md", "# Role Z\n## Responsibilities\n- Version two\n")
    # Re-upload of the exact same (second) content should not add a third version.
    bi_engine.analyze_document("history.md", "# Role Z\n## Responsibilities\n- Version two\n")

    history = bi_engine.document_history("history.md")
    assert len(history) == 2
    assert history[0]["parent_root"] is None
    assert history[1]["parent_root"] == history[0]["merkle_root"]


def test_search_clauses_finds_relevant_clause_by_keyword():
    text = "# Role\n## Responsibilities\n- Investigate customer complaints\n- File quarterly reports\n"
    doc = bi_engine._parse_document("search.md", text)
    results = bi_engine.search_clauses(doc, "complaints")
    assert results
    assert "complaint" in results[0].text.lower()


def test_rank_clauses_by_importance_returns_all_clauses():
    text = "# Role\n## Responsibilities\n- Manage database migrations\n- Manage database backups\n- Unrelated task\n"
    doc = bi_engine._parse_document("rank.md", text)
    ranked = bi_engine.rank_clauses_by_importance(doc)
    assert len(ranked) == 3
    # The two clauses sharing "database" should outrank the unrelated one.
    ranked_texts = [c.text for c in ranked]
    assert ranked_texts.index("Unrelated task") > 0


def test_summarize_document_is_bounded_and_nonempty():
    text = "# Role\n## Responsibilities\n- " + "A very long responsibility description. " * 20 + "\n"
    doc = bi_engine._parse_document("summary.md", text)
    summary = bi_engine.summarize_document(doc, max_chars=200)
    assert summary
    assert len(summary) <= 200
