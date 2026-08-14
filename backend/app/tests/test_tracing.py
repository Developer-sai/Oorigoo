from app.services import tracing


def test_start_and_finish_span_persists_and_computes_duration():
    span = tracing.start_span("run-trace-1", 0, "agent-1", "Test Agent", input_text="do the thing")
    finished = tracing.finish_span(span, status="complete", output_text="done")
    assert finished.status == "complete"
    assert finished.duration_ms is not None

    trace = tracing.get_trace("run-trace-1")
    assert len(trace) == 1
    assert trace[0]["agent_name"] == "Test Agent"
    assert trace[0]["status"] == "complete"


def test_get_span_at_step_index():
    tracing.start_span("run-trace-2", 3, "agent-x", "Step Four", input_text="goal")
    span = tracing.get_span("run-trace-2", 3)
    assert span is not None
    assert span["step_index"] == 3
    assert span["status"] == "running"


def test_get_span_missing_index_is_none():
    assert tracing.get_span("run-trace-2", 999) is None


def test_traced_step_context_manager_finishes_on_success():
    with tracing.traced_step("run-trace-3", 0, "agent-1", "Agent", input_text="in") as span:
        span.output_excerpt = "the actual output"
    trace = tracing.get_trace("run-trace-3")
    assert trace[0]["status"] == "complete"


def test_traced_step_context_manager_records_error_and_reraises():
    import pytest

    with pytest.raises(ValueError):
        with tracing.traced_step("run-trace-4", 0, "agent-1", "Agent"):
            raise ValueError("boom")

    trace = tracing.get_trace("run-trace-4")
    assert trace[0]["status"] == "error"
    assert "boom" in trace[0]["error"]


def test_get_trace_orders_by_step_index():
    tracing.start_span("run-trace-5", 2, "a", "Third", input_text="")
    tracing.start_span("run-trace-5", 0, "b", "First", input_text="")
    tracing.start_span("run-trace-5", 1, "c", "Second", input_text="")
    trace = tracing.get_trace("run-trace-5")
    assert [s["agent_name"] for s in trace] == ["First", "Second", "Third"]
