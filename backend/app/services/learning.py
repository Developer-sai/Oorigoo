"""Self-Improving Workflows -- an honest, verifiable version.

This is NOT fine-tuning or RLHF. When a human reviewer chooses "Modify" in
the Governance Console and edits an agent's output, that correction
(original -> corrected) is stored here, keyed by agent archetype + industry.
On future runs, `corrections_for` is called by the workflow engine and the
most recent corrections for that archetype/industry are injected into the
agent's prompt as worked examples -- so the pipeline measurably incorporates
past human feedback instead of repeating the same mistake indefinitely.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.core import db as _db
from app.core.sanitize import sanitize_text
from app.core.utils import new_id as _id
from app.core.utils import now_iso as _now


class LearningRecord(BaseModel):
    id: str = Field(default_factory=_id)
    archetype: str
    role_title: str
    industry: str
    original_output: str
    corrected_output: str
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
    record = LearningRecord(
        archetype=archetype,
        role_title=role_title,
        industry=industry,
        original_output=sanitize_text(original, max_len=2000),
        corrected_output=sanitize_text(corrected, max_len=2000),
    )
    _records.append(record)
    _db.doc_upsert(_DOC_TABLE, record.id, record.model_dump(), parent_id=archetype, created_at=record.created_at)
    return record


def corrections_for(archetype: str, industry: str, limit: int = 2) -> list[LearningRecord]:
    matches = [r for r in _records if r.archetype == archetype and r.industry == industry]
    return matches[-limit:]


def all_records() -> list[LearningRecord]:
    return list(reversed(_records))


def stats() -> dict:
    by_archetype: dict[str, int] = {}
    for r in _records:
        by_archetype[r.archetype] = by_archetype.get(r.archetype, 0) + 1
    return {"total_corrections": len(_records), "by_archetype": by_archetype}
