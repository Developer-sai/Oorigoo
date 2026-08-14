"""Observability & tracing: one structured span per agent step, persisted
to SQLite (app.core.db trace_spans), so "it broke at step 14 of 30" is
answerable with `get_trace(run_id)[13]` instead of grepping logs after the
fact. Distinct from the WebSocket broadcast events (app.services.
ws_manager) -- those are for a live client watching a run; this is a
durable, queryable record that survives after the run (and any WS
connection) is long gone.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass

from app.core import db as _db
from app.core.utils import new_id as _id
from app.core.utils import now_iso as _now

_EXCERPT_LEN = 500


@dataclass
class Span:
    id: str
    run_id: str
    step_index: int
    agent_id: str
    agent_name: str
    status: str
    started_at: str
    finished_at: str | None = None
    duration_ms: float | None = None
    input_excerpt: str = ""
    output_excerpt: str = ""
    error: str | None = None
    metadata: dict | None = None


def start_span(run_id: str, step_index: int, agent_id: str, agent_name: str, input_text: str = "") -> Span:
    span = Span(
        id=_id(), run_id=run_id, step_index=step_index, agent_id=agent_id, agent_name=agent_name,
        status="running", started_at=_now(), input_excerpt=input_text[:_EXCERPT_LEN], metadata={},
    )
    _db.trace_span_upsert(span.__dict__)
    return span


def finish_span(span: Span, status: str, output_text: str = "", error: str | None = None) -> Span:
    finished_at = _now()
    started = time.strptime(span.started_at[:19], "%Y-%m-%dT%H:%M:%S")
    finished = time.strptime(finished_at[:19], "%Y-%m-%dT%H:%M:%S")
    span.duration_ms = max(0.0, (time.mktime(finished) - time.mktime(started)) * 1000)
    span.status = status
    span.finished_at = finished_at
    span.output_excerpt = output_text[:_EXCERPT_LEN]
    span.error = error[:_EXCERPT_LEN] if error else None
    _db.trace_span_upsert(span.__dict__)
    return span


@contextmanager
def traced_step(run_id: str, step_index: int, agent_id: str, agent_name: str, input_text: str = ""):
    """Context manager form: `with traced_step(...) as span:` finishes the
    span as "complete" on normal exit or "error" (recording the exception
    message) if the block raises, without every call site needing its own
    try/except/finally bookkeeping."""
    span = start_span(run_id, step_index, agent_id, agent_name, input_text)
    try:
        yield span
    except Exception as exc:
        finish_span(span, status="error", error=str(exc))
        raise
    else:
        if span.status == "running":
            finish_span(span, status="complete", output_text=span.output_excerpt)


def get_trace(run_id: str) -> list[dict]:
    """The full ordered span history for a run -- "show me exactly what
    happened at each step" instead of reconstructing it from scattered logs."""
    return _db.trace_spans_for_run(run_id)


def get_span(run_id: str, step_index: int) -> dict | None:
    return _db.trace_span_at(run_id, step_index)
