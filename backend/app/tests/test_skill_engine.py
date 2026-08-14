import io
import zipfile
from pathlib import Path

from app.services import skill_engine
from app.services.skill_parser import parse_skill_md

PDF_SKILL_MD = """---
name: pdf-processing-{suffix}
description: Extract PDF text, fill forms, merge files. Use when handling PDFs.
---
Body text about PDFs.
"""


def _register_pdf_skill(suffix: str):
    frontmatter, body, _ = parse_skill_md(PDF_SKILL_MD.format(suffix=suffix))
    return skill_engine.register_skill(frontmatter, body)


def test_register_and_discover_skill():
    skill = _register_pdf_skill("discover")
    discovered = skill_engine.discover_skills()
    entry = next(d for d in discovered if d["id"] == skill.id)
    assert entry["name"] == "pdf-processing-discover"
    assert "description" in entry
    # Discovery is metadata-only -- no body field at all.
    assert "body" not in entry


def test_get_skill_roundtrip():
    skill = _register_pdf_skill("get")
    fetched = skill_engine.get_skill(skill.id)
    assert fetched.id == skill.id
    assert fetched.body == skill.body


def test_get_skill_unknown_is_none():
    assert skill_engine.get_skill("does-not-exist") is None


def test_bind_skill_restricts_archetypes():
    skill = _register_pdf_skill("bind")
    bound = skill_engine.bind_skill(skill.id, ["specialist", "analyst"])
    assert bound.bound_archetypes == ["analyst", "specialist"]


def test_activation_matches_morphological_variants():
    _register_pdf_skill("activate1")
    activations = skill_engine.activate_skills_for_task(
        "specialist", "Please handle PDF extraction and form filling", ""
    )
    assert any(a.skill_name.startswith("pdf-processing") for a in activations)


def test_activation_none_for_unrelated_task():
    _register_pdf_skill("activate2")
    activations = skill_engine.activate_skills_for_task(
        "specialist", "Completely unrelated task about pizza recipes and toppings", ""
    )
    assert activations == [] or all("pdf" not in a.skill_name for a in activations)


def test_activation_respects_archetype_binding():
    # A description unique to this test -- reusing the shared "pdf-processing"
    # template would tie in score against every other pdf-processing-* skill
    # registered earlier in this same (session-shared) test run, and the
    # default limit=2 cutoff could exclude this specific skill from the
    # top results even though it's a perfect match.
    frontmatter, body, _ = parse_skill_md(
        "---\nname: archetype-binding-test-skill\n"
        "description: A uniquely-worded skill used only to test archetype binding restrictions.\n---\nBody.\n"
    )
    skill = skill_engine.register_skill(frontmatter, body)
    skill_engine.bind_skill(skill.id, ["security"])

    # Bound to "security" only -- a "specialist" task shouldn't activate it
    # even with a perfect keyword match.
    activations = skill_engine.activate_skills_for_task("specialist", skill.frontmatter.description, "")
    assert not any(a.skill_id == skill.id for a in activations)

    activations_security = skill_engine.activate_skills_for_task("security", skill.frontmatter.description, "")
    assert any(a.skill_id == skill.id for a in activations_security)


def test_register_from_zip_extracts_resources_and_extracts_correctly():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("my-zip-skill/SKILL.md", "---\nname: my-zip-skill\ndescription: A skill uploaded as a zip archive for testing.\n---\nBody.\n")
        z.writestr("my-zip-skill/references/REFERENCE.md", "Reference content here.")
        z.writestr("my-zip-skill/scripts/run.py", "print('hi')")

    skill, errors = skill_engine.register_from_zip(buf.getvalue())
    assert errors == []
    assert skill is not None
    assert set(skill.resource_files) == {"references/REFERENCE.md", "scripts/run.py"}
    assert skill_engine.load_resource(skill.id, "references/REFERENCE.md") == "Reference content here."


def test_register_from_zip_rejects_missing_skill_md():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "no SKILL.md here")
    skill, errors = skill_engine.register_from_zip(buf.getvalue())
    assert skill is None
    assert errors


def test_register_from_zip_rejects_bad_archive():
    skill, errors = skill_engine.register_from_zip(b"not a zip file at all")
    assert skill is None
    assert errors


def test_register_from_zip_enforces_name_matches_directory():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("wrapper-dir/SKILL.md", "---\nname: different-name\ndescription: mismatched directory name test.\n---\nBody.\n")
    skill, errors = skill_engine.register_from_zip(buf.getvalue())
    assert skill is None
    assert any("directory" in e for e in errors)


def test_load_resource_rejects_undeclared_path():
    skill = _register_pdf_skill("resource-guard")
    assert skill_engine.load_resource(skill.id, "scripts/not-declared.py") is None


def test_build_export_zip_roundtrips_frontmatter_and_resources():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("export-me/SKILL.md", "---\nname: export-me\ndescription: A skill to test export round-tripping fully.\n---\nBody.\n")
        z.writestr("export-me/assets/template.txt", "template content")

    skill, _errors = skill_engine.register_from_zip(buf.getvalue())
    export_bytes = skill_engine.build_export_zip(skill.id)
    assert export_bytes is not None

    with zipfile.ZipFile(io.BytesIO(export_bytes)) as archive:
        names = archive.namelist()
        assert "export-me/SKILL.md" in names
        assert "export-me/assets/template.txt" in names
        skill_md_content = archive.read("export-me/SKILL.md").decode("utf-8")
        assert "name: export-me" in skill_md_content


def test_build_export_zip_unknown_skill_is_none():
    assert skill_engine.build_export_zip("does-not-exist") is None


def _write_skill_dir(base: Path, dir_name: str, name: str, description: str) -> None:
    skill_dir = base / dir_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\nBuilt-in body text.\n", encoding="utf-8"
    )


def test_load_builtin_skills_registers_every_skill_dir(tmp_path):
    _write_skill_dir(tmp_path, "alpha-skill", "alpha-skill", "First builtin test skill for load_builtin_skills.")
    _write_skill_dir(tmp_path, "beta-skill", "beta-skill", "Second builtin test skill for load_builtin_skills.")

    count = skill_engine.load_builtin_skills(tmp_path)
    assert count == 2
    names = {s.frontmatter.name for s in skill_engine.list_skills() if s.source == "built-in"}
    assert {"alpha-skill", "beta-skill"} <= names


def test_load_builtin_skills_is_idempotent_by_name(tmp_path):
    _write_skill_dir(tmp_path, "gamma-skill", "gamma-skill", "A builtin skill used to test idempotent reloading.")
    skill_engine.load_builtin_skills(tmp_path)
    before_count = len(skill_engine.list_skills())

    skill_engine.load_builtin_skills(tmp_path)  # re-run, same source dir
    after_count = len(skill_engine.list_skills())
    assert after_count == before_count  # no duplicate registered


def test_load_builtin_skills_updates_existing_skill_and_preserves_binding(tmp_path):
    _write_skill_dir(tmp_path, "delta-skill", "delta-skill", "Original description for delta skill testing.")
    skill_engine.load_builtin_skills(tmp_path)
    skill = next(s for s in skill_engine.list_skills() if s.frontmatter.name == "delta-skill")
    skill_engine.bind_skill(skill.id, ["security"])

    # Edit the source SKILL.md on disk and reload -- the existing record
    # should update in place (same id), not create a second one, and the
    # operator's archetype binding should survive the reload.
    _write_skill_dir(tmp_path, "delta-skill", "delta-skill", "Updated description for delta skill testing.")
    skill_engine.load_builtin_skills(tmp_path)

    updated = skill_engine.get_skill(skill.id)
    assert updated.frontmatter.description == "Updated description for delta skill testing."
    assert updated.bound_archetypes == ["security"]


def test_load_builtin_skills_skips_invalid_and_missing_skill_md(tmp_path):
    (tmp_path / "no-skill-md").mkdir()
    (tmp_path / "no-skill-md" / "readme.txt").write_text("not a skill", encoding="utf-8")
    _write_skill_dir(tmp_path, "wrong-name-dir", "different-name", "Name mismatch with directory on purpose.")

    count = skill_engine.load_builtin_skills(tmp_path)
    assert count == 0


def test_load_builtin_skills_missing_directory_returns_zero():
    assert skill_engine.load_builtin_skills(Path("/does/not/exist/at/all")) == 0


def test_real_repo_agents_directory_loads_all_eleven_archetypes():
    """Dogfooding check: the actual repo-root agents/ directory (one
    SKILL.md per Oorigoo archetype) must parse and validate cleanly
    against our own spec parser -- this is what config.AGENTS_DIR resolves
    to and what actually loads at real process startup."""
    from app.core import config

    if config.AGENTS_DIR is None:
        import pytest

        pytest.skip("agents/ directory not present in this environment (e.g. a minimal Docker image)")

    expected_names = {
        "specialist", "analyst", "research", "quality", "operations",
        "compliance", "reporting", "root-cause", "documentation", "security", "human-review",
    }
    count = skill_engine.load_builtin_skills(config.AGENTS_DIR)
    assert count == 11

    loaded_names = {s.frontmatter.name for s in skill_engine.list_skills() if s.source == "built-in"}
    assert expected_names <= loaded_names
