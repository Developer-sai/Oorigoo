import ast
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app.services import bi_engine, langgraph_code_generator, workforce_generator


def _approved_team(text: str = "# Codegen Role\n## Responsibilities\n- Investigate root cause issues\n"):
    role = bi_engine.analyze_document("codegen.md", text)
    team = workforce_generator.generate_workforce(role)
    return workforce_generator.approve_architecture(team.id, "test")


def test_generate_code_is_valid_python_syntax():
    team = _approved_team()
    code = langgraph_code_generator.generate_code(team)
    ast.parse(code)  # raises SyntaxError if this is ever broken


def test_generate_code_contains_every_agent():
    team = _approved_team()
    code = langgraph_code_generator.generate_code(team)
    for agent in team.agents:
        assert agent.id in code


def test_generate_code_wires_interrupt_before_human_review():
    team = _approved_team()
    code = langgraph_code_generator.generate_code(team)
    review = next(a for a in team.agents if a.archetype.value == "human_review")
    assert "interrupt_before" in code
    assert review.id in code.split("interrupt_before = ")[1].split("\n")[0]


def test_generate_code_uses_state_graph_and_compiles_with_checkpointer():
    team = _approved_team()
    code = langgraph_code_generator.generate_code(team)
    assert "StateGraph(GraphState)" in code
    assert "checkpointer=MemorySaver()" in code


def test_generate_code_raises_for_team_with_no_agents():
    from app.core.schemas import BusinessRoleSchema, WorkforceTeam

    empty_team = WorkforceTeam(name="Empty", source_role=BusinessRoleSchema(role_title="X"), agents=[])
    with pytest.raises(ValueError):
        langgraph_code_generator.generate_code(empty_team)


def test_generate_code_safely_embeds_goals_with_quotes_backslashes_and_newlines():
    # JD-derived text can contain anything -- this is the actual correctness
    # requirement ("error-free code"), not just the happy path.
    role = bi_engine.analyze_document(
        "tricky.md",
        '# Tricky "Role" Name\n## Responsibilities\n- Handle text with \'quotes\', "double quotes", '
        "and a backslash \\ plus\n  a continuation line\n",
    )
    team = workforce_generator.generate_workforce(role)
    team = workforce_generator.approve_architecture(team.id, "test")
    code = langgraph_code_generator.generate_code(team)
    ast.parse(code)  # must still parse cleanly despite the adversarial input


def test_generated_code_actually_runs_standalone_via_subprocess():
    """The strongest possible "error-free" guarantee: write the generated
    file to disk and execute it with the same Python/langgraph install the
    rest of the test suite uses, exactly as a user downloading it would."""
    team = _approved_team()
    code = langgraph_code_generator.generate_code(team)

    with tempfile.TemporaryDirectory() as tmp_dir:
        script_path = Path(tmp_dir) / "exported_workflow.py"
        script_path.write_text(code, encoding="utf-8")

        result = subprocess.run(
            [sys.executable, str(script_path)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        assert result.returncode == 0, f"stdout={result.stdout!r} stderr={result.stderr!r}"
        # The pipeline pauses before Human Review -- the script's own
        # print statement should say so rather than silently exiting.
        assert "Paused before" in result.stdout
