import ast
import importlib.util
import io
import sys
import zipfile

import pytest

from app.core.schemas import AgentArchetype
from app.services import dsl_compiler, dsl_validator, workflow_planner


def _support_dsl():
    return workflow_planner._support_triage_template("Support Lead")


def _devops_dsl():
    return workflow_planner._devops_incident_template("SRE")


# ---------------------------------------------------------------------------
# Live executable StateGraph
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_dsl_executes_and_pauses_at_low_confidence_human_review():
    dsl = _support_dsl()
    result = await dsl_compiler.run_dsl(dsl, {"ticket": "Cannot log in after password reset."}, "thread-a")

    assert result["status"] == "paused"
    assert result["next"] == ["human_review"]
    assert [t["node_id"] for t in result["trace"]] == ["classify_ticket", "search_docs", "draft_response", "critic_eval"]
    assert "confidence_score" in result["state"]
    assert isinstance(result["state"]["confidence_score"], float)


@pytest.mark.asyncio
async def test_resume_dsl_completes_after_pause():
    dsl = _support_dsl()
    await dsl_compiler.run_dsl(dsl, {"ticket": "Cannot log in."}, "thread-b")
    resumed = await dsl_compiler.resume_dsl(dsl, "thread-b")

    assert resumed["status"] == "complete"
    assert resumed["next"] == []
    assert [t["node_id"] for t in resumed["trace"]][-1] == "human_review"


@pytest.mark.asyncio
async def test_resume_without_a_paused_run_raises():
    dsl = _support_dsl()
    with pytest.raises(ValueError, match="not paused"):
        await dsl_compiler.resume_dsl(dsl, "never-ran-thread")


@pytest.mark.asyncio
async def test_real_parallel_fan_out_runs_both_branches_and_preserves_both_trace_entries():
    dsl = _devops_dsl()
    result = await dsl_compiler.run_dsl(dsl, {"incident": "Checkout service returning 500s"}, "thread-devops-a")

    trace_ids = [t["node_id"] for t in result["trace"]]
    assert "diagnose_logs" in trace_ids
    assert "diagnose_metrics" in trace_ids
    # Neither branch's trace entry was clobbered by the other's concurrent write.
    assert trace_ids.count("diagnose_logs") == 1
    assert trace_ids.count("diagnose_metrics") == 1
    assert result["state"]["log_findings"] and result["state"]["metric_findings"]


@pytest.mark.asyncio
async def test_two_independent_threads_do_not_interfere():
    dsl = _support_dsl()
    r1 = await dsl_compiler.run_dsl(dsl, {"ticket": "Issue A"}, "thread-iso-1")
    r2 = await dsl_compiler.run_dsl(dsl, {"ticket": "Issue B"}, "thread-iso-2")
    assert r1["thread_id"] == "thread-iso-1"
    assert r2["thread_id"] == "thread-iso-2"
    assert r1["state"]["ticket"] == "Issue A"
    assert r2["state"]["ticket"] == "Issue B"


# ---------------------------------------------------------------------------
# Standalone Python export
# ---------------------------------------------------------------------------

def test_generate_standalone_code_parses_for_every_template():
    for _keywords, builder in workflow_planner._TEMPLATES:
        code = dsl_compiler.generate_standalone_code(builder("Test Role"))
        ast.parse(code)  # would raise on a bug, same as the source module's own self-check


def test_generate_standalone_code_rejects_empty_workflow():
    from app.core.schemas import WorkflowGraphDSL

    with pytest.raises(ValueError, match="no nodes"):
        dsl_compiler.generate_standalone_code(WorkflowGraphDSL(name="empty"))


def _exec_standalone(dsl, tmp_path, module_name):
    code = dsl_compiler.generate_standalone_code(dsl)
    path = tmp_path / "workflow.py"
    path.write_text(code, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    # Registering in sys.modules before exec_module matters here: the
    # generated file has `from __future__ import annotations`, so its
    # class annotations (Annotated[dict, merge_state]) are lazy strings --
    # langgraph resolves them via typing.get_type_hints(), which looks up
    # the class's globals through sys.modules[cls.__module__]. Skipping
    # this step (as a normal `python workflow.py` run never would, since
    # that always registers as __main__) leaves globalns empty and
    # "Annotated" unresolvable.
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.asyncio
async def test_standalone_export_actually_runs_with_conditional_branching(tmp_path):
    dsl = _support_dsl()
    module = _exec_standalone(dsl, tmp_path, "standalone_support")
    compiled = module.build_graph()

    config = {"configurable": {"thread_id": "demo"}}
    initial = {"data": dict.fromkeys(dsl.state_schema, "")}
    await compiled.ainvoke(initial, config)
    state = await compiled.aget_state(config)
    assert state.next == ("human_review",)


@pytest.mark.asyncio
async def test_standalone_export_actually_runs_with_real_parallel_fan_out(tmp_path):
    dsl = _devops_dsl()
    module = _exec_standalone(dsl, tmp_path, "standalone_devops")
    compiled = module.build_graph()

    config = {"configurable": {"thread_id": "demo"}}
    initial = {"data": dict.fromkeys(dsl.state_schema, "")}
    await compiled.ainvoke(initial, config)
    state = await compiled.aget_state(config)
    assert state.values["data"].get("log_findings")
    assert state.values["data"].get("metric_findings")


# ---------------------------------------------------------------------------
# ZIP bundle
# ---------------------------------------------------------------------------

def test_build_zip_contains_expected_files_and_valid_python():
    dsl = _support_dsl()
    zip_bytes = dsl_compiler.build_zip(dsl)
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))

    names = set(zf.namelist())
    assert names == {"workflow.py", "app.py", "templates/index.html", "requirements.txt", "sample_input.json", "README.md"}
    ast.parse(zf.read("workflow.py").decode())
    ast.parse(zf.read("app.py").decode())
    assert dsl.name in zf.read("README.md").decode()


# ---------------------------------------------------------------------------
# WorkforceTeam adapter
# ---------------------------------------------------------------------------

def test_to_workforce_team_linearizes_with_human_review_last():
    dsl = _support_dsl()
    team = dsl_compiler.to_workforce_team(dsl)

    ordered = sorted(team.agents, key=lambda a: a.order)
    assert [a.order for a in ordered] == list(range(len(ordered)))
    assert ordered[-1].archetype == AgentArchetype.HUMAN_REVIEW
    assert ordered[-1].requires_human_approval is True
    assert ordered[0].name == "Classify Ticket & Sentiment"


def test_to_workforce_team_respects_parallel_fan_in_ordering():
    dsl = _devops_dsl()
    team = dsl_compiler.to_workforce_team(dsl)
    ordered = sorted(team.agents, key=lambda a: a.order)
    names_by_order = [a.name for a in ordered]

    triage_idx = names_by_order.index("Triage Incident")
    logs_idx = names_by_order.index("Diagnose Logs")
    metrics_idx = names_by_order.index("Diagnose Metrics")
    synthesis_idx = names_by_order.index("Root Cause Synthesis")
    review_idx = names_by_order.index("Human Review Checkpoint")

    assert triage_idx < logs_idx
    assert triage_idx < metrics_idx
    assert logs_idx < synthesis_idx
    assert metrics_idx < synthesis_idx
    assert synthesis_idx < review_idx


def test_to_workforce_team_is_pending_approval_and_carries_dsl_description():
    dsl = _support_dsl()
    team = dsl_compiler.to_workforce_team(dsl)
    assert team.architecture_status.value == "pending_approval"
    assert team.role_research_summary == dsl.description
    assert team.name == dsl.name


# ---------------------------------------------------------------------------
# State-graph view (for StateGraphCanvas.jsx reuse)
# ---------------------------------------------------------------------------

def test_to_state_graph_view_matches_state_graph_engine_node_edge_shape():
    dsl = _support_dsl()
    view = dsl_compiler.to_state_graph_view(dsl)

    node_ids = {n["id"] for n in view["nodes"]}
    assert "__start__" in node_ids and "__end__" in node_ids
    for n in view["nodes"]:
        assert {"id", "label", "category", "x", "y"} <= n.keys()
    for e in view["edges"]:
        assert {"source", "target", "relation", "kind"} <= e.keys()
    assert any(e["kind"] == "conditional" for e in view["edges"])


def test_every_template_compiles_validates_and_exports_cleanly():
    """End-to-end smoke test across the whole template library: valid per
    dsl_validator, live-compilable, standalone-code-parseable, ZIP-buildable,
    and linearizable -- catches a template-specific bug in any one path."""
    for _keywords, builder in workflow_planner._TEMPLATES:
        dsl = builder("Test Role")
        assert dsl_validator.validate(dsl).is_valid

        dsl_compiler.compile_live_graph(dsl)  # must not raise
        ast.parse(dsl_compiler.generate_standalone_code(dsl))
        dsl_compiler.build_zip(dsl)  # must not raise

        team = dsl_compiler.to_workforce_team(dsl)
        assert len(team.agents) == len(dsl.nodes)
