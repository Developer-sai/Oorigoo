from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from app.core import config
from app.core.auth import get_current_user
from app.core.schemas import BusinessRoleSchema
from app.scenarios.quality_analyst import DEMO_DOCUMENT, DEMO_FILENAME
from app.services import bi_engine

router = APIRouter(prefix="/api/documents", tags=["documents"], dependencies=[Depends(get_current_user)])


@router.post("/upload", response_model=BusinessRoleSchema)
async def upload_document(file: UploadFile) -> BusinessRoleSchema:
    """Analyze a single document (kept for simple single-JD uploads)."""
    return await _analyze_one(file)


@router.post("/upload-many", response_model=BusinessRoleSchema)
async def upload_documents(files: list[UploadFile]) -> BusinessRoleSchema:
    """Analyze a job description plus any number of supporting company docs
    (policies, SOPs, handbooks) and merge them into one role definition.
    The first file is treated as the primary JD."""
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    roles = [await _analyze_one(f) for f in files]
    return bi_engine.merge_roles(roles)


async def _analyze_one(file: UploadFile) -> BusinessRoleSchema:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail=f"'{file.filename}' is empty")
    if len(raw) > config.MAX_UPLOAD_BYTES:
        limit_mb = config.MAX_UPLOAD_BYTES // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"'{file.filename}' exceeds the {limit_mb}MB upload limit")
    text = bi_engine.extract_text(file.filename or "document.txt", raw)
    if not text.strip():
        raise HTTPException(status_code=422, detail=f"Could not extract any text from '{file.filename}'")
    return bi_engine.analyze_document(file.filename or "document", text)


@router.post("/demo", response_model=BusinessRoleSchema)
async def load_demo_document() -> BusinessRoleSchema:
    return bi_engine.analyze_document(DEMO_FILENAME, DEMO_DOCUMENT)
