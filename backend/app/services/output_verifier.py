"""Output verification: checks generated text for code/JSON syntax errors,
leftover prompt placeholders (`[INSERT HERE]`, `TODO`, `<insert_x>`), and
basic structural red flags before it's accepted. This is the real
acceptance check for workflow_engine's bounded self-correction loop --
previously that loop only checked output length, which caught "the model
returned nothing" but not "the model returned syntactically broken code"
or "the model left a template placeholder unfilled."
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field

_PLACEHOLDER_RE = re.compile(
    r"\[(?:INSERT|YOUR|ENTER|ADD|REPLACE|TODO|FIXME|NOTE)[^\]]*\]|\bTODO\b|\bFIXME\b|<insert_[^>]+>",
    re.IGNORECASE,
)
_PYTHON_BLOCK_RE = re.compile(r"```(?:python|py)\n(.*?)\n```", re.DOTALL)
_JSON_BLOCK_RE = re.compile(r"```json\n(.*?)\n```", re.DOTALL)
_MIN_LENGTH = 15


@dataclass
class VerificationResult:
    is_valid: bool
    score: float  # 0.0-1.0 confidence
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"is_valid": self.is_valid, "score": round(self.score, 2), "issues": self.issues}


@dataclass
class VerifierStats:
    """Aggregate pass/fail counts, for the "verification pass rate" figure
    shown on the ROI dashboard (app.services.metrics). Deliberately
    decoupled from verify() itself (a pure function, easy to unit test) --
    callers explicitly record() the result that actually matters to them,
    e.g. workflow_engine records only the *final* outcome of a step's
    self-correction loop, not every intermediate retry attempt.
    """

    total_checks: int = 0
    passed: int = 0

    def record(self, result: VerificationResult) -> None:
        self.total_checks += 1
        if result.is_valid:
            self.passed += 1

    def pass_rate(self) -> float:
        return round(self.passed / self.total_checks, 4) if self.total_checks else 1.0

    def to_dict(self) -> dict:
        return {"total_checks": self.total_checks, "passed": self.passed, "pass_rate": self.pass_rate()}


_stats = VerifierStats()


def get_stats() -> dict:
    return _stats.to_dict()


def record(result: VerificationResult) -> None:
    _stats.record(result)


def _check_code_blocks(text: str) -> list[str]:
    issues: list[str] = []
    for idx, block in enumerate(_PYTHON_BLOCK_RE.findall(text), 1):
        try:
            ast.parse(block)
        except SyntaxError as exc:
            issues.append(f"Python code block #{idx} has a syntax error: {exc.msg} (line {exc.lineno})")
    for idx, block in enumerate(_JSON_BLOCK_RE.findall(text), 1):
        try:
            json.loads(block)
        except json.JSONDecodeError as exc:
            issues.append(f"JSON code block #{idx} is invalid: {exc.msg}")
    return issues


def verify(output: str, archetype: str = "") -> VerificationResult:
    text = output.strip()
    if not text:
        return VerificationResult(is_valid=False, score=0.0, issues=["Output is completely empty."])

    issues: list[str] = []
    score = 1.0

    if len(text) < _MIN_LENGTH:
        issues.append(f"Output is unusually short (< {_MIN_LENGTH} characters).")
        score -= 0.3

    placeholders = set(_PLACEHOLDER_RE.findall(text))
    if placeholders:
        issues.append(f"Contains unresolved placeholders: {', '.join(list(placeholders)[:3])}")
        score -= 0.25 * len(placeholders)

    code_issues = _check_code_blocks(text)
    if code_issues:
        issues.extend(code_issues)
        score -= 0.3 * len(code_issues)

    if archetype == "quality" and not any(w in text.lower() for w in ("error", "pass", "valid", "fail")):
        issues.append("Quality Agent output lacks an explicit pass/fail/validation assessment.")
        score -= 0.15

    score = max(0.0, min(1.0, score))
    has_hard_failure = any("syntax error" in i or "is invalid" in i for i in issues)
    is_valid = score >= 0.6 and not has_hard_failure

    return VerificationResult(is_valid=is_valid, score=score, issues=issues)
