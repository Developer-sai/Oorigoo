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


# ---------------------------------------------------------------------------
# Free-form prompt fallback -- a conversational prompt with no markdown
# headings/bullets at all, not a structured JD/SOP.
# ---------------------------------------------------------------------------

FREE_FORM_PROMPT = (
    "I need someone to handle customer support escalations for our SaaS product.\n"
    "They should triage tickets, coach junior support reps, track first response time and CSAT,\n"
    "and make sure we follow our refund policy and escalate anything involving a data breach immediately.\n"
    "They work with Zendesk and Slack daily."
)


def test_free_form_prompt_produces_a_clean_role_title_not_the_whole_sentence():
    role = bi_engine.analyze_document("prompt.txt", "I need a Senior DevOps Engineer to manage our CI/CD pipeline.")
    assert role.role_title == "Senior Devops Engineer To Manage Our Ci/Cd Pipeline"
    assert role.role_title != "I need a Senior DevOps Engineer to manage our CI/CD pipeline."


def test_free_form_prompt_falls_back_to_prose_when_no_lead_in_pattern_matches():
    role = bi_engine.analyze_document("prompt.txt", "Handles customer escalations and coaches junior reps daily.")
    assert role.role_title  # non-empty, some reasonable truncation of the prose
    assert len(role.role_title.split()) <= 8


def test_free_form_prompt_is_not_left_completely_empty():
    role = bi_engine.analyze_document("prompt.txt", FREE_FORM_PROMPT)
    assert role.responsibilities  # previously: completely empty
    assert any("triage" in r.lower() for r in role.responsibilities)


def test_free_form_prompt_still_finds_a_business_rule_by_keyword():
    role = bi_engine.analyze_document("prompt.txt", FREE_FORM_PROMPT)
    assert any("policy" in r.lower() for r in role.business_rules)


def test_free_form_prompt_default_buckets_unmatched_fragments_as_responsibilities():
    # "track first response time and CSAT" doesn't hit the kpis vocabulary
    # ("kpi", "metric", "target"...) but is still real content -- it should
    # land in responsibilities (the default), not be silently dropped.
    role = bi_engine.analyze_document("prompt.txt", FREE_FORM_PROMPT)
    all_text = " ".join(role.responsibilities).lower()
    assert "csat" in all_text or "response time" in all_text


def test_a_prose_sentence_that_merely_looks_header_like_still_triggers_the_fallback():
    # Regression test: "...follow our refund policy..." alone scores >=2
    # against the business_rules header vocabulary and would open a
    # SectionNode with zero clauses -- doc.sections truthy but empty of
    # content. The real trigger must be "did any section capture a clause",
    # not "did any line look header-ish".
    text = "We need someone to follow our refund policy carefully and handle every case with empathy."
    doc = bi_engine._parse_document("prompt.txt", text)
    assert doc.sections and not any(s.clauses for s in doc.sections)  # confirms the trap is real
    role = bi_engine.analyze_document("prompt.txt", text)
    assert role.responsibilities or role.business_rules  # not silently empty


def test_structured_document_path_is_completely_unaffected():
    """The exact same assertions as test_analyze_document_extracts_sections
    -- proves the free-form fallback change didn't alter structured-document
    behavior at all."""
    role = bi_engine.analyze_document("sales.md", SALES_JD)
    assert role.role_title == "Sales Rep"
    assert "Prospect leads" in role.responsibilities
    assert "Win rate" in role.kpis
    assert any("Discounts" in r for r in role.business_rules)


def test_empty_and_whitespace_only_text_does_not_crash():
    role = bi_engine.analyze_document("empty.txt", "   \n  \n")
    assert role.role_title  # still produces something, never raises
