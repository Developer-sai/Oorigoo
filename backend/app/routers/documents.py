from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel

from app.core import config
from app.core.auth import get_current_user
from app.core.schemas import BusinessRoleSchema
from app.scenarios.quality_analyst import DEMO_DOCUMENT, DEMO_FILENAME
from app.services import bi_engine

router = APIRouter(prefix="/api/documents", tags=["documents"], dependencies=[Depends(get_current_user)])

# First bytes that a genuine file of each type actually starts with. Doesn't
# prove the file is well-formed, but catches "renamed a .exe to .pdf" and
# similar tricks that extension-only checks miss.
_MAGIC_BYTES: dict[str, bytes] = {
    ".pdf": b"%PDF",
    ".docx": b"PK\x03\x04",  # docx is a zip archive
}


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


def _validate_file_type(filename: str, raw: bytes) -> None:
    ext = Path(filename).suffix.lower()
    if ext not in config.ALLOWED_UPLOAD_EXTENSIONS:
        allowed = ", ".join(sorted(config.ALLOWED_UPLOAD_EXTENSIONS))
        raise HTTPException(
            status_code=415,
            detail=f"'{filename}': unsupported file type. Allowed: {allowed}",
        )

    expected_magic = _MAGIC_BYTES.get(ext)
    if expected_magic and not raw.startswith(expected_magic):
        raise HTTPException(
            status_code=415,
            detail=f"'{filename}' doesn't look like a valid {ext} file (content doesn't match its extension)",
        )

    if ext in (".txt", ".md"):
        # No reliable magic bytes for plain text -- reject anything that's
        # clearly binary instead (null bytes, or mostly non-printable).
        sample = raw[:4096]
        if b"\x00" in sample:
            raise HTTPException(status_code=415, detail=f"'{filename}' doesn't look like a plain text file")


async def _analyze_one(file: UploadFile) -> BusinessRoleSchema:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail=f"'{file.filename}' is empty")
    if len(raw) > config.MAX_UPLOAD_BYTES:
        limit_mb = config.MAX_UPLOAD_BYTES // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"'{file.filename}' exceeds the {limit_mb}MB upload limit")
    _validate_file_type(file.filename or "document.txt", raw)
    text = bi_engine.extract_text(file.filename or "document.txt", raw)
    if not text.strip():
        raise HTTPException(status_code=422, detail=f"Could not extract any text from '{file.filename}'")
    return bi_engine.analyze_document(file.filename or "document", text)


@router.post("/demo", response_model=BusinessRoleSchema)
async def load_demo_document() -> BusinessRoleSchema:
    return bi_engine.analyze_document(DEMO_FILENAME, DEMO_DOCUMENT)


class ParseTextRequest(BaseModel):
    text: str
    filename: str = "pasted-text.md"


@router.post("/parse-text", response_model=BusinessRoleSchema)
async def parse_text(body: ParseTextRequest) -> BusinessRoleSchema:
    """Same extraction as /upload, for a JD or workflow prompt typed/pasted
    directly rather than uploaded as a file -- the Fast Workflow Builder's
    entry point for anyone without a document on hand."""
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
    return bi_engine.analyze_document(body.filename, body.text)
