from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel

from app.core.auth import get_current_user
from app.core.schemas import AgentSkillManifest, SkillValidationResult
from app.services import learning, skill_engine
from app.services.skill_parser import parse_skill_md

router = APIRouter(prefix="/api/skills", tags=["skills"], dependencies=[Depends(get_current_user)])


@router.get("", response_model=list[AgentSkillManifest])
async def list_skills() -> list[AgentSkillManifest]:
    return skill_engine.list_skills()


@router.get("/discover")
async def discover_skills() -> list[dict]:
    """Phase-1 progressive disclosure: name+description only for every
    registered skill (~100 tokens/skill)."""
    return skill_engine.discover_skills()


class ValidateRequest(BaseModel):
    content: str


@router.post("/validate", response_model=SkillValidationResult)
async def validate_skill(body: ValidateRequest) -> SkillValidationResult:
    """Dry-run validation of raw SKILL.md text against the agentskills.io
    spec -- nothing is registered."""
    _frontmatter, _body, result = parse_skill_md(body.content)
    return result


@router.post("/upload", response_model=AgentSkillManifest)
async def upload_skill(file: UploadFile) -> AgentSkillManifest:
    """Accepts a .zip skill package (SKILL.md at the root or in a
    matching-named subdirectory, plus optional scripts/references/assets)
    or a bare .md file."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="uploaded file is empty")

    filename = (file.filename or "").lower()
    if filename.endswith(".zip"):
        skill, errors = skill_engine.register_from_zip(raw)
        if skill is None:
            raise HTTPException(status_code=422, detail="; ".join(errors))
        return skill

    content = raw.decode("utf-8", errors="replace")
    frontmatter, body, result = parse_skill_md(content)
    if frontmatter is None:
        raise HTTPException(status_code=422, detail="; ".join(result.errors))
    return skill_engine.register_skill(frontmatter, body, source="uploaded")


@router.get("/{skill_id}", response_model=AgentSkillManifest)
async def get_skill(skill_id: str) -> AgentSkillManifest:
    skill = skill_engine.get_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


class BindRequest(BaseModel):
    archetypes: list[str]


@router.post("/{skill_id}/bind", response_model=AgentSkillManifest)
async def bind_skill(skill_id: str, body: BindRequest) -> AgentSkillManifest:
    """Restricts a skill to specific agent archetypes (empty list = usable
    by every archetype -- the default a freshly registered skill starts with)."""
    skill = skill_engine.bind_skill(skill_id, body.archetypes)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


@router.get("/{skill_id}/export")
async def export_skill(skill_id: str) -> Response:
    """A standard agentskills.io .zip package -- directly usable by any
    compliant external tool (Claude Code, Cursor, Copilot, Goose)."""
    zip_bytes = skill_engine.build_export_zip(skill_id)
    if zip_bytes is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    skill = skill_engine.get_skill(skill_id)
    return Response(
        content=zip_bytes, media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{skill.frontmatter.name}.zip"'},
    )


@router.post("/distill/{record_id}", response_model=AgentSkillManifest)
async def distill_learning_record(record_id: str) -> AgentSkillManifest:
    """Compiles a governance-console human correction into a standard
    agentskills.io skill (see app.services.learning.distill_to_skill) and
    registers it, so a pattern a human taught Oorigoo becomes reusable --
    inside Oorigoo's own prompt injection, and exportable to any other
    agentskills.io-compatible tool."""
    record = learning.get_record(record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Learning record not found")
    frontmatter, body = learning.distill_to_skill(record)
    return skill_engine.register_skill(frontmatter, body, source="distilled")
