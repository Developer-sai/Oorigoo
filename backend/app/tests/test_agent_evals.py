from app.core.schemas import AgentArchetype, BusinessRoleSchema, StepResult, StepStatus, WorkflowRun
from app.services import agent_evals


def _run(steps: list[StepResult], final_report: str = "final") -> WorkflowRun:
    return WorkflowRun(team_id="t1", team_name="Team", steps=steps, final_report=final_report)


def test_evaluate_run_scores_clean_run_highly():
    role = BusinessRoleSchema(role_title="Role", kpis=["Win rate"], required_skills=["negotiation"])
    steps = [
        StepResult(agent_id="a1", agent_name="Specialist", archetype=AgentArchetype.SPECIALIST, order=0,
                   status=StepStatus.COMPLETE, output="Focused on improving the win rate through better negotiation tactics."),
        StepResult(agent_id="a2", agent_name="Review", archetype=AgentArchetype.HUMAN_REVIEW, order=1,
                   status=StepStatus.APPROVED, output=""),
    ]
    report = agent_evals.evaluate_run(_run(steps), source_role=role)
    assert report.score > 0.7
    assert report.passed is True


def test_evaluate_run_flags_stuck_step():
    steps = [
        StepResult(agent_id="a1", agent_name="Stuck", archetype=AgentArchetype.ANALYST, order=0, status=StepStatus.PENDING),
    ]
    report = agent_evals.evaluate_run(_run(steps))
    assert any("never reached a terminal status" in f for f in report.findings)


def test_evaluate_run_flags_suspiciously_short_output():
    steps = [
        StepResult(agent_id="a1", agent_name="Short", archetype=AgentArchetype.REPORTING, order=0,
                   status=StepStatus.COMPLETE, output="ok"),
    ]
    report = agent_evals.evaluate_run(_run(steps))
    assert any("suspiciously little output" in f for f in report.findings)


def test_evaluate_run_flags_ungrounded_output():
    role = BusinessRoleSchema(role_title="Role", kpis=["conversion rate optimization"], required_skills=["copywriting expertise"])
    steps = [
        StepResult(agent_id="a1", agent_name="Off Topic", archetype=AgentArchetype.ANALYST, order=0,
                   status=StepStatus.COMPLETE, output="The weather today is sunny with a light breeze from the west."),
    ]
    report = agent_evals.evaluate_run(_run(steps), source_role=role)
    assert any("ungrounded" in f for f in report.findings)


def test_evaluate_run_fails_when_governance_not_resolved():
    steps = [
        StepResult(agent_id="a1", agent_name="Review", archetype=AgentArchetype.HUMAN_REVIEW, order=0, status=StepStatus.AWAITING_APPROVAL),
    ]
    report = agent_evals.evaluate_run(_run(steps))
    assert report.passed is False
    assert any("governance was not cleanly resolved" in f for f in report.findings)


def test_evaluate_run_empty_steps_scores_zero():
    report = agent_evals.evaluate_run(_run([]))
    assert report.score == 0.0
