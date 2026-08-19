import pytest

from app.core.schemas import GovernanceDecision, RunStatus
from app.services import bi_engine, governance, team_budget, workflow_engine, workforce_generator


def test_response_cache_hits_for_identical_archetype_prompt_and_context():
    cache = workflow_engine._response_cache
    key = cache.key_for("specialist", "same prompt", "same context")
    assert cache.get(key) is None

    cache.put(key, "computed output")
    assert cache.get(key) == "computed output"

    # Recomputing the exact same key material (same archetype/prompt/context)
    # must produce the identical key -- this is what lets workflow_engine's
    # node closure skip a redundant LLM call for a repeated step.
    same_key_again = cache.key_for("specialist", "same prompt", "same context")
    assert same_key_again == key
    assert cache.get(same_key_again) == "computed output"


def test_response_cache_misses_when_context_differs():
    cache = workflow_engine._response_cache
    key_a = cache.key_for("specialist", "same prompt", "context A")
    key_b = cache.key_for("specialist", "same prompt", "context B")
    assert key_a != key_b


@pytest.mark.asyncio
async def test_full_run_populates_response_cache():
    role = bi_engine.analyze_document(
        "cache.md", "# Cache Role\n## Responsibilities\n- Investigate root cause issues\n"
    )
    team = workforce_generator.generate_workforce(role)
    workforce_generator.approve_architecture(team.id, "test")
    before = len(workflow_engine._response_cache._store)

    run = await workflow_engine.start_run(team, seed_context=role.raw_text_excerpt)
    after = len(workflow_engine._response_cache._store)
    assert after > before  # each non-human-review step adds (or reuses) a cache entry

    await workflow_engine.resume_after_decision(run.id, GovernanceDecision.APPROVE, None)


def test_is_resumable_true_for_paused_run_with_known_team():
    role = bi_engine.analyze_document(
        "resumable.md", "# Resumable Role\n## Responsibilities\n- Do a thing\n"
    )
    team = workforce_generator.generate_workforce(role)
    workflow_engine._teams["fake-run-id"] = team
    from app.core.schemas import RunStatus as RS
    from app.core.schemas import StepResult, WorkflowRun

    run = WorkflowRun(id="fake-run-id", team_id=team.id, team_name=team.name, status=RS.PAUSED_FOR_APPROVAL,
                       steps=[StepResult(agent_id="a", agent_name="A", archetype=team.agents[0].archetype, order=0)])
    workflow_engine._runs["fake-run-id"] = run
    assert workflow_engine.is_resumable("fake-run-id") is True


def test_is_resumable_false_for_completed_run():
    role = bi_engine.analyze_document(
        "done.md", "# Done Role\n## Responsibilities\n- Do a thing\n"
    )
    team = workforce_generator.generate_workforce(role)
    from app.core.schemas import RunStatus as RS
    from app.core.schemas import StepResult, WorkflowRun

    workflow_engine._teams["done-run-id"] = team
    run = WorkflowRun(id="done-run-id", team_id=team.id, team_name=team.name, status=RS.COMPLETE,
                       steps=[StepResult(agent_id="a", agent_name="A", archetype=team.agents[0].archetype, order=0)])
    workflow_engine._runs["done-run-id"] = run
    assert workflow_engine.is_resumable("done-run-id") is False


def test_is_resumable_false_for_unknown_run():
    assert workflow_engine.is_resumable("never-created-run-id") is False


@pytest.mark.asyncio
async def test_paused_run_survives_simulated_restart_and_can_still_be_resumed():
    role = bi_engine.analyze_document(
        "restart.md", "# Restart Role\n## Responsibilities\n- Do a thing\n"
    )
    team = workforce_generator.generate_workforce(role)
    workforce_generator.approve_architecture(team.id, "test")
    run = await workflow_engine.start_run(team)
    assert run.status == RunStatus.PAUSED_FOR_APPROVAL

    # Simulate a process restart: clear the in-memory run/team caches (but
    # not the SQLite-backed checkpoint or the persisted WorkflowRun/team
    # data) and reload from disk, the same as a fresh process's module
    # import would do.
    del workflow_engine._runs[run.id]
    del workflow_engine._teams[run.id]
    workflow_engine._load_runs()

    assert workflow_engine.get_run(run.id) is not None
    assert workflow_engine.get_run(run.id).status == RunStatus.PAUSED_FOR_APPROVAL
    assert workflow_engine.is_resumable(run.id)

    pending = [r for r in governance.list_pending() if r.run_id == run.id]
    assert pending

    final_run = await workflow_engine.resume_after_decision(run.id, GovernanceDecision.APPROVE, None)
    assert final_run.status == RunStatus.COMPLETE


@pytest.mark.asyncio
async def test_run_halts_when_team_budget_is_exceeded():
    role = bi_engine.analyze_document(
        "budget.md", "# Budget Role\n## Responsibilities\n- Investigate root cause issues\n"
    )
    team = workforce_generator.generate_workforce(role)
    workforce_generator.approve_architecture(team.id, "test")

    team_budget.set_monthly_budget(team.id, 0.0)
    team_budget.record(team.id, 0.01)  # any spend at all now exceeds a $0 cap
    assert team_budget.is_exceeded(team.id)

    with pytest.raises(team_budget.BudgetExceededError):
        await workflow_engine.start_run(team)

    # The halted run is left in a clean, inspectable ERROR state, not stuck
    # mid-flight or silently lost.
    runs = [r for r in workflow_engine.list_runs() if r.team_id == team.id]
    assert runs
    halted = runs[0]
    assert halted.status == RunStatus.ERROR
    assert "budget" in halted.final_report.lower()
