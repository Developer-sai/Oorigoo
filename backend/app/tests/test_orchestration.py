from app.services import bi_engine, orchestration, workforce_generator
from app.services.orchestration import OrchestrationStrategy


def _team():
    role = bi_engine.analyze_document(
        "orch.md", "# Orchestration Role\n## Responsibilities\n- Investigate root cause issues\n"
    )
    return workforce_generator.generate_workforce(role)


def test_single_agent_strategy_returns_specialist_and_review_only():
    team = _team()
    plan = orchestration.plan(team, OrchestrationStrategy.SINGLE_AGENT)
    archetypes = {a.archetype.value for a in plan}
    assert archetypes == {"specialist", "human_review"}


def test_linear_pipeline_strategy_matches_declared_order():
    team = _team()
    plan = orchestration.plan(team, OrchestrationStrategy.LINEAR_PIPELINE)
    assert plan == sorted(team.agents, key=lambda a: a.order)


def test_dependency_graph_strategy_matches_linear_order_for_default_pipeline():
    team = _team()
    plan = orchestration.plan(team, OrchestrationStrategy.DEPENDENCY_GRAPH)
    assert plan is not None
    assert [a.name for a in plan] == [a.name for a in sorted(team.agents, key=lambda a: a.order)]


def test_dependency_graph_strategy_none_for_unknown_team():
    from app.core.schemas import BusinessRoleSchema, WorkforceTeam

    fake_team = WorkforceTeam(name="Ghost Team", source_role=BusinessRoleSchema(role_title="X"))
    plan = orchestration.plan(fake_team, OrchestrationStrategy.DEPENDENCY_GRAPH)
    assert plan is None


def test_describe_failure_mode_returns_text_for_every_strategy():
    for strategy in OrchestrationStrategy:
        description = orchestration.describe_failure_mode(strategy)
        assert isinstance(description, str)
        assert description
