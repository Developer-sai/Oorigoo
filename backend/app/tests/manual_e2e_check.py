"""End-to-end smoke test: demo doc -> role -> workforce -> LangGraph run -> approve -> report.

Don't run this alongside a live `uvicorn` process pointed at the same data/
directory -- both processes share the same persisted state files but keep
separate in-memory LangGraph checkpoints, so each one's startup cleanup
(see workflow_engine._load_runs) will mark the OTHER process's still-active
runs as orphaned. This is a real limitation of file-based, no-database
persistence with multiple processes; a proper datastore removes it.
"""
import asyncio

from app.core.schemas import GovernanceDecision
from app.services import bi_engine, governance, langgraph_code_generator, workflow_engine, workforce_generator

_JD = (
    "# Quality Analyst - Insurance Claims Operations\n"
    "## Responsibilities\n"
    "- Collect and triage customer complaint data across claims and policy servicing\n"
    "- Analyze recurring errors in claims processing and underwriting decisions\n"
    "- Investigate root causes behind repeated policyholder complaints\n"
    "## Business Rules\n"
    "- All regulatory submissions must be reviewed by a compliance-trained analyst\n"
    "## KPIs\n"
    "- Complaint resolution time\n"
    "- Claims error rate\n"
)


async def main() -> None:
    role = bi_engine.analyze_document("quality_analyst.md", _JD)
    print("Role:", role.role_title, "| industry:", role.industry)
    print("Responsibilities:", len(role.responsibilities), "Tasks:", len(role.tasks), "KPIs:", role.kpis)
    assert role.responsibilities, "expected responsibilities to be extracted"

    team = workforce_generator.generate_workforce(role)
    print("\nWorkforce:", team.name, "| architecture_status:", team.architecture_status.value)
    print("Role research brief:", team.role_research_summary[:200])
    for agent in sorted(team.agents, key=lambda a: a.order):
        print(f"  [{agent.order}] {agent.name} ({agent.archetype.value}) approval={agent.requires_human_approval}")
        print(f"      rationale: {agent.rationale}")
    print(f"Estimated savings: {team.estimated_hours_saved_per_week}h/week, ${team.estimated_cost_saved_per_month_usd}/mo")
    assert any(a.requires_human_approval for a in team.agents), "expected a human-review checkpoint"

    team = workforce_generator.approve_architecture(team.id, approved_by="e2e-script")
    print("Architecture approved by:", team.approved_by, "at", team.approved_at)

    code = langgraph_code_generator.generate_code(team)
    print(f"\nGenerated standalone LangGraph code: {len(code)} chars, {code.count(chr(10))} lines")

    run = await workflow_engine.start_run(team, seed_context=role.raw_text_excerpt)
    print("\nRun status after start:", run.status.value)
    for step in run.steps:
        print(f"  {step.agent_name}: {step.status.value}")
    assert run.status.value == "paused_for_approval", f"expected pause, got {run.status.value}"

    pending = [r for r in governance.list_pending() if r.run_id == run.id]
    assert pending, "expected a pending governance request for this run"
    req = pending[0]
    print("\nGovernance request:", req.step_agent_name, "->", req.recommendation[:80], "...")

    final_run = await workflow_engine.resume_after_decision(req.run_id, GovernanceDecision.APPROVE, None)
    print("\nRun status after approval:", final_run.status.value)
    for step in final_run.steps:
        print(f"  {step.agent_name}: {step.status.value}")
    assert final_run.status.value == "complete", f"expected complete, got {final_run.status.value}"
    assert final_run.final_report, "expected a final report"
    print("\nFinal report snippet:", final_run.final_report[:200])

    print("\nE2E TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
