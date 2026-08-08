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

import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from app.core import db as _db


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    record = LearningRecord(
        archetype=archetype,
        role_title=role_title,
        industry=industry,
        original_output=original,
        corrected_output=corrected,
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
