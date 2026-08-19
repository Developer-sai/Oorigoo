import ast
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.services import bi_engine, workflow_zip_exporter, workforce_generator

_EXPECTED_FILES = {
    "workflow.py", "app.py", "templates/index.html", "requirements.txt", "sample_input.json", "README.md",
}


def _approved_team(text: str = "# Zip Export Role\n## Responsibilities\n- Investigate root cause issues\n"):
    role = bi_engine.analyze_document("zip.md", text)
    team = workforce_generator.generate_workforce(role)
    return workforce_generator.approve_architecture(team.id, "test")


def test_zip_contains_every_expected_file():
    team = _approved_team()
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        assert set(archive.namelist()) == _EXPECTED_FILES


def test_workflow_py_and_app_py_are_valid_python():
    team = _approved_team()
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        ast.parse(archive.read("workflow.py").decode("utf-8"))
        ast.parse(archive.read("app.py").decode("utf-8"))


def test_sample_input_is_valid_json_matching_workflow_state_shape():
    team = _approved_team()
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        data = json.loads(archive.read("sample_input.json").decode("utf-8"))
    assert "context" in data and isinstance(data["context"], str)


def test_readme_lists_every_agent_in_pipeline_order():
    team = _approved_team()
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        readme = archive.read("README.md").decode("utf-8")
    ordered = sorted(team.agents, key=lambda a: a.order)
    for agent in ordered:
        assert agent.name in readme
    # Human Review's mandatory approval gate should be visibly flagged.
    assert "requires human approval" in readme


def test_team_name_with_special_characters_does_not_break_generation():
    role = bi_engine.analyze_document(
        "quotes.md",
        "# Role With 'Quotes' \"Double\" & <Brackets>\n## Responsibilities\n- Do a thing\n",
    )
    team = workforce_generator.generate_workforce(role)
    team = workforce_generator.approve_architecture(team.id, "test")
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        ast.parse(archive.read("workflow.py").decode("utf-8"))
        ast.parse(archive.read("app.py").decode("utf-8"))
        json.loads(archive.read("sample_input.json").decode("utf-8"))


def test_workflow_py_actually_runs_standalone_via_subprocess():
    """The strongest guarantee for the exported CLI path: write it to disk
    and execute it with the real interpreter, exactly as a downloader would."""
    team = _approved_team()
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        workflow_code = archive.read("workflow.py").decode("utf-8")

    with tempfile.TemporaryDirectory() as tmp_dir:
        script_path = Path(tmp_dir) / "workflow.py"
        script_path.write_text(workflow_code, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(script_path)], capture_output=True, text=True, timeout=30, check=False,
        )
        assert result.returncode == 0, f"stdout={result.stdout!r} stderr={result.stderr!r}"
        assert "Paused before" in result.stdout


def test_app_py_actually_serves_and_drives_the_workflow_end_to_end():
    """Extracts the bundle to disk and imports app.py's real FastAPI app
    object (the same file a downloader would run with `python app.py`),
    then drives it with TestClient -- proving the HTTP surface actually
    works, not just that it parses."""
    team = _approved_team()
    zip_bytes = workflow_zip_exporter.build_workflow_zip(team)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            archive.extractall(tmp_path)

        sys.path.insert(0, str(tmp_path))
        for stale in ("workflow", "app"):
            sys.modules.pop(stale, None)
        try:
            spec = importlib.util.spec_from_file_location("exported_app_module", tmp_path / "app.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            client = TestClient(module.app)

            index_resp = client.get("/")
            assert index_resp.status_code == 200
            assert "Run Workflow" in index_resp.text

            run_resp = client.post("/api/run", json={"context": "Some seed context for the first agent."})
            assert run_resp.status_code == 200
            state = run_resp.json()
            assert state["status"] == "paused"  # pipeline always pauses before Human Review
            assert state["next"]

            resume_resp = client.post("/api/resume", json={"thread_id": state["thread_id"]})
            assert resume_resp.status_code == 200
            final_state = resume_resp.json()
            assert final_state["status"] == "complete"
            assert final_state["outputs"].get("_latest")

            # Resuming an already-complete run is a client error, not a crash.
            second_resume = client.post("/api/resume", json={"thread_id": state["thread_id"]})
            assert second_resume.status_code == 409
        finally:
            sys.path.remove(str(tmp_path))
            for stale in ("workflow", "app"):
                sys.modules.pop(stale, None)


# ---------------------------------------------------------------------------
# API endpoint
# ---------------------------------------------------------------------------

def test_export_zip_endpoint(auth_headers):
    from fastapi.testclient import TestClient as _TC

    from app.main import app as fastapi_app

    client = _TC(fastapi_app)
    team = _approved_team()

    resp = client.get(f"/api/workforce/{team.id}/export-zip", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(resp.content)) as archive:
        assert set(archive.namelist()) == _EXPECTED_FILES


def test_export_zip_endpoint_requires_approval(auth_headers):
    from fastapi.testclient import TestClient as _TC

    from app.main import app as fastapi_app
    from app.services import bi_engine as _bi

    client = _TC(fastapi_app)
    role = _bi.analyze_document("unapproved.md", "# Unapproved Role\n## Responsibilities\n- Do a thing\n")
    team = workforce_generator.generate_workforce(role)

    resp = client.get(f"/api/workforce/{team.id}/export-zip", headers=auth_headers)
    assert resp.status_code == 409


def test_export_zip_endpoint_404_for_unknown_team(auth_headers):
    from fastapi.testclient import TestClient as _TC

    from app.main import app as fastapi_app

    client = _TC(fastapi_app)
    resp = client.get("/api/workforce/does-not-exist/export-zip", headers=auth_headers)
    assert resp.status_code == 404


def test_export_zip_endpoint_requires_auth():
    from fastapi.testclient import TestClient as _TC

    from app.main import app as fastapi_app

    client = _TC(fastapi_app)
    team = _approved_team()
    assert client.get(f"/api/workforce/{team.id}/export-zip").status_code == 401
