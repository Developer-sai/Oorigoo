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
