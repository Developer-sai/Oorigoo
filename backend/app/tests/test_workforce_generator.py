from app.services import bi_engine, workforce_generator

ENGINEERING_JD = """# Backend Engineer

## Responsibilities
- Debug production incidents and perform root cause analysis
- Patch security vulnerabilities and manage access control
- Review pull requests from teammates
"""

MARKETING_JD = """# Marketing Manager

## Responsibilities
- Plan multi-channel marketing campaigns
- Analyze campaign performance and conversion metrics
"""


def test_specialist_and_human_review_always_present():
    role = bi_engine.analyze_document("x.md", "# Role X\n## Responsibilities\n- Do the thing\n")
    team = workforce_generator.generate_workforce(role)
    archetypes = {a.archetype.value for a in team.agents}

    assert "specialist" in archetypes
    assert "human_review" in archetypes
    human_review_agents = [a for a in team.agents if a.archetype.value == "human_review"]
    assert human_review_agents[0].requires_human_approval is True


def test_specialist_agent_is_named_for_the_role():
    role = bi_engine.analyze_document("x.md", "# Data Analyst\n## Responsibilities\n- Build dashboards\n")
    team = workforce_generator.generate_workforce(role)
    specialist = next(a for a in team.agents if a.archetype.value == "specialist")
    assert role.role_title in specialist.name


def test_engineering_role_triggers_root_cause_and_security():
    role = bi_engine.analyze_document("eng.md", ENGINEERING_JD)
    team = workforce_generator.generate_workforce(role)
    archetypes = {a.archetype.value for a in team.agents}
    assert "root_cause" in archetypes
    assert "security" in archetypes


def test_marketing_role_does_not_trigger_security_or_compliance():
    role = bi_engine.analyze_document("mkt.md", MARKETING_JD)
    team = workforce_generator.generate_workforce(role)
    archetypes = {a.archetype.value for a in team.agents}
    assert "security" not in archetypes
    assert "compliance" not in archetypes


def test_agents_are_ordered_with_human_review_last():
    role = bi_engine.analyze_document("eng.md", ENGINEERING_JD)
    team = workforce_generator.generate_workforce(role)
    ordered = sorted(team.agents, key=lambda a: a.order)
    assert ordered[-1].archetype.value == "human_review"


def test_savings_estimate_is_positive():
    role = bi_engine.analyze_document("x.md", "# Role X\n## Responsibilities\n- Do a thing\n- Do another\n")
    team = workforce_generator.generate_workforce(role)
    assert team.estimated_hours_saved_per_week > 0
    assert team.estimated_cost_saved_per_month_usd > 0


def test_get_and_list_teams_round_trip():
    role = bi_engine.analyze_document("x.md", "# Role X\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)
    assert workforce_generator.get_team(team.id).id == team.id
    assert any(t.id == team.id for t in workforce_generator.list_teams())


def test_risk_score_is_higher_for_regulated_industry():
    low_risk = bi_engine.analyze_document("low.md", "# Marketing Manager\n## Responsibilities\n- Plan campaigns\n")
    high_risk = bi_engine.analyze_document(
        "high.md",
        "# Claims Adjuster\n## Responsibilities\n- Review insurance claims\n"
        "## Risks\n- GDPR exposure\n- SOX violation\n- Regulatory penalty\n"
        "## Business Rules\n- Must escalate high-value claims\n- Must log every decision\n",
    )
    assert workforce_generator.risk_score(high_risk) > workforce_generator.risk_score(low_risk)
    assert workforce_generator.risk_score(high_risk) >= 0.5


def test_risk_gated_approval_adds_checkpoint_for_high_risk_role_only_when_opted_in():
    high_risk = bi_engine.analyze_document(
        "gated.md",
        "# Underwriter\n## Responsibilities\n- Review insurance policy applications\n- Patch access control gaps\n"
        "## Risks\n- GDPR exposure\n- SOX violation\n- Regulatory penalty\n"
        "## Business Rules\n- Must escalate high-value claims\n- Must log every decision\n",
    )

    default_team = workforce_generator.generate_workforce(high_risk)
    gated_agents = [a for a in default_team.agents if a.archetype.value in ("compliance", "security")]
    assert gated_agents and all(not a.requires_human_approval for a in gated_agents)

    opted_in_team = workforce_generator.generate_workforce(high_risk, risk_gated_approval=True)
    opted_in_gated_agents = [a for a in opted_in_team.agents if a.archetype.value in ("compliance", "security")]
    assert opted_in_gated_agents and all(a.requires_human_approval for a in opted_in_gated_agents)


def test_generated_workforce_starts_pending_approval_with_research_and_rationale():
    role = bi_engine.analyze_document(
        "research.md", "# Research Role\n## Responsibilities\n- Investigate root cause issues\n"
    )
    team = workforce_generator.generate_workforce(role)

    assert team.architecture_status.value == "pending_approval"
    assert team.approved_by is None
    assert team.role_research_summary  # a background research brief was generated, not left empty
    assert all(agent.rationale for agent in team.agents)  # every agent explains why it's in the pipeline


def test_approve_architecture_transitions_status_and_records_approver():
    role = bi_engine.analyze_document("approve.md", "# Approve Role\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)

    approved = workforce_generator.approve_architecture(team.id, approved_by="Jane Reviewer")
    assert approved.architecture_status.value == "approved"
    assert approved.approved_by == "Jane Reviewer"
    assert approved.approved_at

    # The change is persisted, not just returned -- get_team() reflects it too.
    assert workforce_generator.get_team(team.id).architecture_status.value == "approved"


def test_approve_architecture_returns_none_for_unknown_team():
    assert workforce_generator.approve_architecture("does-not-exist", "someone") is None
