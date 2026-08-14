"""Evals for agents: you can't test a trajectory the way you test a
function. A unit test checks one call's output against one expected
value; a WorkflowRun is a whole sequence of steps whose *joint* behavior
matters -- did every step reach a real terminal state, did governance
actually get consulted before anything left the platform, did any step's
output go completely ungrounded from the source document. This module
scores a full run against that kind of rubric and returns findings, not a
pass/fail assertion.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.schemas import AgentArchetype, BusinessRoleSchema, StepStatus, WorkflowRun

_WORD_RE = re.compile(r"[a-z0-9]+")
_MIN_OUTPUT_CHARS = 20
_TERMINAL_STATUSES = (
    StepStatus.COMPLETE, StepStatus.APPROVED, StepStatus.MODIFIED, StepStatus.REJECTED,
)


@dataclass
class EvalReport:
    run_id: str
    score: float
    passed: bool
    findings: list[str] = field(default_factory=list)
    per_step: list[dict] = field(default_factory=list)


def _grounding_overlap(output: str, role: BusinessRoleSchema) -> float:
    """Crude but real hallucination-adjacent signal: fraction of the
    role's significant vocabulary (KPIs/skills/rules, words > 4 chars)
    that also appears somewhere in the step's output. Not proof of
    correctness -- a step can use none of these words and still be
    correct -- but a step that shares *zero* vocabulary with the role
    it's supposedly working on is worth a human's attention.
    """
    role_words = set()
    for text in role.kpis + role.required_skills + role.business_rules + role.responsibilities:
        role_words.update(w for w in _WORD_RE.findall(text.lower()) if len(w) > 4)
    if not role_words:
        return 1.0  # nothing to ground against -- don't penalize
    output_words = set(_WORD_RE.findall(output.lower()))
    return len(role_words & output_words) / len(role_words)


def evaluate_run(run: WorkflowRun, source_role: BusinessRoleSchema | None = None) -> EvalReport:
    findings: list[str] = []
    per_step: list[dict] = []
    step_scores: list[float] = []

    review_step = next((s for s in run.steps if s.archetype == AgentArchetype.HUMAN_REVIEW), None)
    if review_step is not None and review_step.status not in (
        StepStatus.APPROVED, StepStatus.MODIFIED, StepStatus.REJECTED, StepStatus.PENDING,
    ):
        findings.append(
            f"Human Review step ended in status '{review_step.status.value}' -- governance was not "
            f"cleanly resolved (approved/modified/rejected)."
        )

    for step in run.steps:
        step_findings: list[str] = []
        step_score = 1.0

        if step.status not in _TERMINAL_STATUSES:
            step_findings.append(f"step '{step.agent_name}' never reached a terminal status (stuck at '{step.status.value}')")
            step_score -= 0.5

        if step.archetype != AgentArchetype.HUMAN_REVIEW and step.status == StepStatus.COMPLETE:
            if len(step.output.strip()) < _MIN_OUTPUT_CHARS:
                step_findings.append(f"step '{step.agent_name}' produced suspiciously little output ({len(step.output)} chars)")
                step_score -= 0.3

            if source_role is not None:
                overlap = _grounding_overlap(step.output, source_role)
                if overlap < 0.05:
                    step_findings.append(
                        f"step '{step.agent_name}' output shares almost no vocabulary with the source role "
                        f"(overlap={overlap:.2f}) -- possibly ungrounded"
                    )
                    step_score -= 0.2

        step_score = max(0.0, step_score)
        step_scores.append(step_score)
        per_step.append({"agent_name": step.agent_name, "status": step.status.value, "score": round(step_score, 2), "findings": step_findings})
        findings.extend(step_findings)

    overall = sum(step_scores) / len(step_scores) if step_scores else 0.0
    return EvalReport(run_id=run.id, score=round(overall, 3), passed=overall >= 0.7 and not any(
        "governance was not cleanly resolved" in f for f in findings
    ), findings=findings, per_step=per_step)
