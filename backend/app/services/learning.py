"""Self-Improving Workflows -- an honest, verifiable version.

This is NOT fine-tuning or RLHF. When a human reviewer chooses "Modify" in
the Governance Console and edits an agent's output, that correction
(original -> corrected) is stored here, keyed by agent archetype + industry.
On future runs, `corrections_for` is called by the workflow engine and
past corrections for that archetype/industry are injected into the agent's
prompt as worked examples -- so the pipeline measurably incorporates past
human feedback instead of repeating the same mistake indefinitely.

── CS techniques applied ───────────────────────────────────────────────────
1. Cosine-similarity reranking: each correction's original_output is
   embedded at write time (reusing memory_store's existing hashing
   embedder -- no new model/dependency). At read time, if the caller
   supplies the current task's context, corrections_for() ranks by
   embedding similarity to that context instead of by naive recency
   (`records[-limit:]`), so the examples surfaced are the ones actually
   relevant to what the agent is about to do. Callers that don't pass
   context (or older records with no stored embedding) fall back to
   recency, so this stays backward compatible.
2. Diff-based guideline distillation: rather than injecting the full
   corrected_output verbatim as a "past example," record_correction() runs
   the original and corrected text through our own Myers diff (app.
   services.text_diff -- the same O(ND) algorithm used for document/IaC
   diffing elsewhere) and extracts a short, explicit "don't do X, do Y
   instead" guideline from the actual changed lines. A distilled rule is a
   more direct instruction than "here's a whole corrected paragraph, infer
   the pattern yourself."
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field

from app.core import db as _db
from app.core.sanitize import sanitize_text
from app.core.utils import new_id as _id
from app.core.utils import now_iso as _now
from app.services.memory_store import HashingEmbeddingFunction
from app.services.text_diff import myers_diff

_embedder = HashingEmbeddingFunction()


def _distill_guideline(original: str, corrected: str) -> tuple[str, str]:
    """Returns (trigger_rule, guideline): a short description of when this
    correction applies, and what to do instead -- extracted from the first
    delete/insert pair Myers diff finds between the original and corrected
    text (line-by-line). Falls back to a generic tone/formatting guideline
    when the diff is all-insert, all-delete, or produces no changed lines
    (e.g. whitespace-only edits)."""
    orig_lines = [l.strip() for l in original.splitlines() if l.strip()]
    corr_lines = [l.strip() for l in corrected.splitlines() if l.strip()]
    ops = myers_diff(orig_lines, corr_lines)

    deleted = [line for op, line in ops if op == "delete"]
    inserted = [line for op, line in ops if op == "insert"]

    if deleted and inserted:
        return (
            f"When output resembles: {deleted[0][:80]}",
            f"Prefer instead: {inserted[0][:80]}",
        )
    if inserted:
        return (
            "When output is missing content the reviewer expects",
            f"Include: {inserted[0][:80]}",
        )
    return (
        "General tone/formatting correction",
        f"Match the reviewer's preferred style: {corrected[:80]}",
    )


class LearningRecord(BaseModel):
    id: str = Field(default_factory=_id)
    archetype: str
    role_title: str
    industry: str
    original_output: str
    corrected_output: str
    trigger_rule: str = ""
    guideline: str = ""
    times_applied: int = 0
    embedding: list[float] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)


_DOC_TABLE = "learning_records"
_records: list[LearningRecord] = []


def _load() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            _records.append(LearningRecord.model_validate(raw))
        except Exception:
            continue


_load()


def record_correction(
    archetype: str, role_title: str, industry: str, original: str, corrected: str
) -> LearningRecord:
    # Sanitized at write time: this text gets re-injected verbatim into future
    # agent prompts via corrections_for(), so it needs to be clean once, here,
    # rather than trusted to be re-sanitized correctly at every future read site.
    clean_original = sanitize_text(original, max_len=2000)
    clean_corrected = sanitize_text(corrected, max_len=2000)
    trigger_rule, guideline = _distill_guideline(clean_original, clean_corrected)
    record = LearningRecord(
        archetype=archetype,
        role_title=role_title,
        industry=industry,
        original_output=clean_original,
        corrected_output=clean_corrected,
        trigger_rule=trigger_rule,
        guideline=guideline,
        embedding=_embedder.embed(clean_original).tolist(),
    )
    _records.append(record)
    _db.doc_upsert(_DOC_TABLE, record.id, record.model_dump(), parent_id=archetype, created_at=record.created_at)
    return record


def corrections_for(archetype: str, industry: str, context: str = "", limit: int = 2) -> list[LearningRecord]:
    matches = [r for r in _records if r.archetype == archetype and r.industry == industry]
    if not matches or not context:
        selected = matches[-limit:]
        _mark_applied(selected)
        return selected

    query_vector = _embedder.embed(context)

    def _similarity(record: LearningRecord) -> float:
        if not record.embedding:
            return -1.0  # no stored embedding (pre-upgrade record) -- rank last, not error
        return float(np.dot(query_vector, np.array(record.embedding, dtype=np.float32)))

    ranked = sorted(matches, key=_similarity, reverse=True)
    selected = ranked[:limit]
    _mark_applied(selected)
    return selected


def _mark_applied(records: list[LearningRecord]) -> None:
    """In-memory only (matches this module's existing pattern of not
    re-persisting on every read) -- times_applied resets to whatever was
    last durably written on a restart, but accumulates correctly for the
    life of the process, which is what app.services.metrics's "learning
    velocity" figure actually needs: usage this session, not forever."""
    for record in records:
        record.times_applied += 1


def all_records() -> list[LearningRecord]:
    return list(reversed(_records))


def get_record(record_id: str) -> LearningRecord | None:
    return next((r for r in _records if r.id == record_id), None)


def distill_to_skill(record: LearningRecord):
    """Compiles a single human correction into an agentskills.io-compliant
    SKILL.md (see app.services.skill_engine.register_skill), so a pattern
    a human taught Oorigoo can be exported and reused directly in any
    other agentskills.io-compatible tool (Claude Code, Cursor, Copilot,
    Goose), not just inside Oorigoo's own prompt injection. Pure
    conversion -- does not register anything itself, callers decide
    whether/when to call skill_engine.register_skill() with the result.
    """
    from app.services.constrained_decoding import sanitize_resource_name
    from app.services.skill_parser import SkillFrontmatter

    name = sanitize_resource_name(f"{record.archetype}-{record.industry}-{record.id[:8]}")
    description = (
        f"{record.trigger_rule or 'A human-taught correction'} for {record.archetype} agents in the "
        f"{record.industry} industry. {record.guideline}"
    )[:1024]

    frontmatter = SkillFrontmatter(
        name=name,
        description=description,
        metadata={"source": "oorigoo-learning", "archetype": record.archetype, "industry": record.industry},
    )
    body = (
        f"# {record.trigger_rule or 'Correction guideline'}\n\n"
        f"{record.guideline}\n\n"
        "## Example\n\n"
        f"**Before (rejected by a human reviewer):**\n\n{record.original_output}\n\n"
        f"**After (what the reviewer actually wanted):**\n\n{record.corrected_output}\n"
    )
    return frontmatter, body


def stats() -> dict:
    by_archetype: dict[str, int] = {}
    for r in _records:
        by_archetype[r.archetype] = by_archetype.get(r.archetype, 0) + 1
    return {"total_corrections": len(_records), "by_archetype": by_archetype}
