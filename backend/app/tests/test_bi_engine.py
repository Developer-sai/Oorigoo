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
