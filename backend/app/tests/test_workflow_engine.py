import pytest

from app.core.schemas import GovernanceDecision
from app.services import bi_engine, governance, workflow_engine, workforce_generator

_JD = (
    "# Quality Analyst - Insurance Claims Operations\n"
    "## Responsibilities\n"
    "- Collect and triage customer complaint data across claims and policy servicing\n"
    "- Investigate root causes behind repeated policyholder complaints\n"
    "## Business Rules\n"
    "- All regulatory submissions must be reviewed by a compliance-trained analyst\n"
)


@pytest.mark.asyncio
async def test_full_workflow_lifecycle_approve():
    role = bi_engine.analyze_document("quality_analyst.md", _JD)
    team = workforce_generator.generate_workforce(role)
    workforce_generator.approve_architecture(team.id, "test")

    run = await workflow_engine.start_run(team, seed_context=role.raw_text_excerpt)
    assert run.status.value == "paused_for_approval"
    assert workflow_engine.is_resumable(run.id)

    pending = [r for r in governance.list_pending() if r.run_id == run.id]
    assert pending, "expected a governance request for the paused run"

    final_run = await workflow_engine.resume_after_decision(run.id, GovernanceDecision.APPROVE, None)
    assert final_run.status.value == "complete"
    assert final_run.final_report
    assert all(s.status.value == "complete" for s in final_run.steps)


@pytest.mark.asyncio
async def test_reject_halts_the_workflow():
    role = bi_engine.analyze_document("reject.md", "# Reject Role\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)
    workforce_generator.approve_architecture(team.id, "test")

    run = await workflow_engine.start_run(team)
    final_run = await workflow_engine.resume_after_decision(run.id, GovernanceDecision.REJECT, None)

    assert final_run.status.value == "error"
    assert "rejected" in final_run.final_report.lower()


@pytest.mark.asyncio
async def test_modify_replaces_final_report_and_feeds_learning():
    role = bi_engine.analyze_document("modify.md", "# Modify Role\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)
    workforce_generator.approve_architecture(team.id, "test")

    run = await workflow_engine.start_run(team)
    pending = [r for r in governance.list_pending() if r.run_id == run.id]
    req = pending[0]

    final_run = await workflow_engine.resume_after_decision(
        run.id, GovernanceDecision.MODIFY, "This is the corrected report."
    )
    assert final_run.status.value == "complete"
    assert final_run.final_report == "This is the corrected report."
    assert req.producer_archetype  # needed by the caller to record a learning correction


@pytest.mark.asyncio
async def test_start_run_rejects_unapproved_architecture():
    role = bi_engine.analyze_document("unapproved.md", "# Unapproved Role\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)  # PENDING_APPROVAL by default -- never approved here

    with pytest.raises(workflow_engine.ArchitectureNotApprovedError):
        await workflow_engine.start_run(team)
