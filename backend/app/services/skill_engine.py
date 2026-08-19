"""Skill registration, progressive-disclosure indexing, activation
matching, and on-disk resource access -- the runtime half of the
agentskills.io integration (app.services.skill_parser handles parsing/
validation).

── Progressive disclosure (per the spec) ───────────────────────────────────
1. Discovery: discover_skills() returns name+description only
   (~100 tokens/skill) for every registered skill -- what's resident at
   all times.
2. Activation: activate_skills_for_task() scores a task's prompt/context
   against skill *descriptions only* (still no body text inspected), and
   only for skills that clear the relevance threshold does the caller then
   load the full SKILL.md body via skill_body_for_prompt().
3. Resources: load_resource() reads a single file under scripts/
   references/assets from disk, on demand, for one specific activated
   skill -- never preloaded during discovery or activation.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from app.core import config
from app.core import db as _db
from app.core.schemas import AgentSkillManifest, SkillActivation, SkillFrontmatter
from app.services.skill_parser import parse_skill_md, serialize_skill_md

_DOC_TABLE = "agent_skills"
_WORD_RE = re.compile(r"[a-z0-9]+")

_skills: dict[str, AgentSkillManifest] = {}


def _load() -> None:
    for raw in _db.doc_all(_DOC_TABLE):
        try:
            skill = AgentSkillManifest.model_validate(raw)
            _skills[skill.id] = skill
        except Exception:
            continue


_load()


def load_builtin_skills(agents_dir: Path | None = None) -> int:
    """Registers Oorigoo's own built-in agent skills -- one SKILL.md per
    archetype under the repo-root `agents/` directory (see config.
    AGENTS_DIR) -- as source="built-in" skills, so every one of Oorigoo's
    default archetypes is a genuine, spec-compliant, inspectable/editable/
    exportable agentskills.io skill instead of instructions hidden inside
    workforce_generator.py's Python dicts.

    Idempotent by name: re-running this (every process start) updates an
    existing built-in skill's frontmatter/body in place from whatever is
    currently on disk, rather than creating a duplicate, and preserves any
    bound_archetypes an operator has already configured for it via the
    Skills Hub. Gracefully does nothing if agents_dir doesn't exist (e.g.
    a Docker image that didn't copy it in) or a given SKILL.md fails
    validation -- a malformed built-in skill is skipped, not a startup
    failure.

    Note: built-in skills' resource_files always stays empty here even if
    a future agents/<name>/ gains a scripts/references/assets subfolder --
    load_resource() only reads from DATA_DIR/skills/{id}/ (where uploaded
    zip resources get extracted to), not from the agents/ source tree.
    None of the shipped built-ins currently have resource files, so this
    is a known, currently-inert limitation rather than a live bug.
    """
    directory = agents_dir if agents_dir is not None else config.AGENTS_DIR
    if directory is None or not directory.is_dir():
        return 0

    existing_by_name = {s.frontmatter.name: s for s in _skills.values() if s.source == "built-in"}
    loaded = 0
    for skill_dir in sorted(p for p in directory.iterdir() if p.is_dir()):
        skill_md_path = skill_dir / "SKILL.md"
        if not skill_md_path.is_file():
            continue
        content = skill_md_path.read_text(encoding="utf-8", errors="replace")
        frontmatter, body, _result = parse_skill_md(content, expected_dir_name=skill_dir.name)
        if frontmatter is None:
            continue  # invalid built-in SKILL.md -- skip it rather than fail startup

        existing = existing_by_name.get(frontmatter.name)
        if existing is not None:
            existing.frontmatter = frontmatter
            existing.body = body
            _persist(existing)
        else:
            skill = AgentSkillManifest(frontmatter=frontmatter, body=body, source="built-in")
            _skills[skill.id] = skill
            _persist(skill)
        loaded += 1
    return loaded


def _persist(skill: AgentSkillManifest) -> None:
    _db.doc_upsert(_DOC_TABLE, skill.id, skill.model_dump(by_alias=True), created_at=skill.created_at)


def _skill_dir(skill_id: str) -> Path:
    return config.DATA_DIR / "skills" / skill_id


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register_skill(
    frontmatter: SkillFrontmatter, body: str, source: str = "uploaded", resource_files: list[str] | None = None,
) -> AgentSkillManifest:
    skill = AgentSkillManifest(frontmatter=frontmatter, body=body, source=source, resource_files=resource_files or [])
    _skills[skill.id] = skill
    _persist(skill)
    return skill


def register_from_zip(zip_bytes: bytes) -> tuple[AgentSkillManifest | None, list[str]]:
    """Extracts a skill package (SKILL.md at the archive root, plus
    optional scripts/references/assets), validates it, persists resource
    files to disk under DATA_DIR/skills/{id}/, and registers the skill.
    Returns (manifest_or_none, errors)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        return None, ["uploaded file is not a valid .zip archive"]

    names = archive.namelist()
    skill_md_name = next((n for n in names if Path(n).name == "SKILL.md"), None)
    if skill_md_name is None:
        return None, ["archive does not contain a SKILL.md file"]

    content = archive.read(skill_md_name).decode("utf-8", errors="replace")
    skill_root = Path(skill_md_name).parent  # "" if SKILL.md is at the archive root
    expected_dir_name = skill_root.name or None
    frontmatter, body, result = parse_skill_md(content, expected_dir_name=expected_dir_name)
    if frontmatter is None:
        return None, result.errors

    skill = AgentSkillManifest(frontmatter=frontmatter, body=body, source="uploaded")

    resource_files: list[str] = []
    dest_dir = _skill_dir(skill.id)
    for name in names:
        if name.endswith("/"):
            continue
        try:
            rel = Path(name).relative_to(skill_root) if skill_root != Path(".") else Path(name)
        except ValueError:
            continue  # file lives outside the skill's own directory in the archive -- ignore it
        if str(rel) == "SKILL.md":
            continue
        # Path.parts, not a raw string prefix check: `rel` uses the OS's
        # native separator (backslash on Windows), so `str(rel).startswith
        # ("references/")` silently never matches there -- parts[0] is
        # separator-independent.
        if not rel.parts or rel.parts[0] not in ("scripts", "references", "assets"):
            continue  # ignore anything outside the spec's recognized directories
        # Guard against zip-slip: reject any path that escapes the skill's own directory.
        target = (dest_dir / rel).resolve()
        if dest_dir.resolve() not in target.parents:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(name))
        resource_files.append(str(rel).replace("\\", "/"))

    skill.resource_files = resource_files
    _skills[skill.id] = skill
    _persist(skill)
    return skill, []


# ---------------------------------------------------------------------------
# Discovery, lookup, binding
# ---------------------------------------------------------------------------

def discover_skills() -> list[dict]:
    """Phase 1: metadata only (~100 tokens/skill)."""
    return [{"id": s.id, "name": s.frontmatter.name, "description": s.frontmatter.description} for s in _skills.values()]


def list_skills() -> list[AgentSkillManifest]:
    return sorted(_skills.values(), key=lambda s: s.created_at, reverse=True)


def get_skill(skill_id: str) -> AgentSkillManifest | None:
    return _skills.get(skill_id)


def bind_skill(skill_id: str, archetypes: list[str]) -> AgentSkillManifest | None:
    skill = _skills.get(skill_id)
    if skill is None:
        return None
    skill.bound_archetypes = sorted(set(archetypes))
    _persist(skill)
    return skill


# ---------------------------------------------------------------------------
# Activation matching
# ---------------------------------------------------------------------------

def _keyword_overlap(description: str, text: str) -> float:
    """Fraction of the description's words that also appear in `text`.
    Substring matching (not exact word equality) so ordinary morphological
    variants -- "form"/"forms", "fill"/"filling", "extract"/"extraction"
    -- still count as a match without needing a real stemmer; a task
    description and a task prompt are rarely word-for-word identical even
    when they're clearly about the same thing."""
    desc_words = _WORD_RE.findall(description.lower())
    if not desc_words:
        return 0.0
    text_words = _WORD_RE.findall(text.lower())
    matched = sum(1 for dw in set(desc_words) if any(dw in tw or tw in dw for tw in text_words))
    return matched / len(set(desc_words))


def activate_skills_for_task(
    archetype: str, prompt: str, context: str = "", threshold: float = 0.15, limit: int = 2,
) -> list[SkillActivation]:
    """Phase 2: scores every candidate skill's *description* (not body --
    progressive disclosure means the body stays unloaded until a skill
    actually activates) against the task's prompt+context, returning the
    top matches above `threshold`."""
    combined = f"{prompt} {context[:500]}"
    candidates = [s for s in _skills.values() if not s.bound_archetypes or archetype in s.bound_archetypes]

    scored = [(s, _keyword_overlap(s.frontmatter.description, combined)) for s in candidates]
    scored = [(s, score) for s, score in scored if score >= threshold]
    scored.sort(key=lambda pair: -pair[1])

    return [
        SkillActivation(skill_id=s.id, skill_name=s.frontmatter.name, matched_on=s.frontmatter.description[:80], score=round(score, 3))
        for s, score in scored[:limit]
    ]


def skill_body_for_prompt(skill_id: str) -> str:
    """Phase 2 continued: the full SKILL.md body, loaded only once a skill
    has actually activated (see activate_skills_for_task)."""
    skill = _skills.get(skill_id)
    return skill.body if skill else ""


# ---------------------------------------------------------------------------
# On-demand resource access
# ---------------------------------------------------------------------------

def load_resource(skill_id: str, resource_rel_path: str) -> str | None:
    """Phase 3: on-demand file access. Only ever reads a path this specific
    skill actually declared in resource_files -- never an arbitrary path,
    and never preloaded."""
    skill = _skills.get(skill_id)
    if skill is None or resource_rel_path not in skill.resource_files:
        return None
    path = _skill_dir(skill_id) / resource_rel_path
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8", errors="ignore")


# ---------------------------------------------------------------------------
# Export -- a valid agentskills.io package, usable by any compliant tool
# ---------------------------------------------------------------------------

def build_export_zip(skill_id: str) -> bytes | None:
    skill = _skills.get(skill_id)
    if skill is None:
        return None

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        skill_md = serialize_skill_md(skill.frontmatter, skill.body)
        archive.writestr(f"{skill.frontmatter.name}/SKILL.md", skill_md)
        for rel_path in skill.resource_files:
            content = load_resource(skill_id, rel_path)
            if content is not None:
                archive.writestr(f"{skill.frontmatter.name}/{rel_path}", content)
    return buffer.getvalue()


load_builtin_skills()
