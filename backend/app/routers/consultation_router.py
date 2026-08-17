"""Pre-decision workforce consultation API -- see app.services.consultation
for why this exists and how it differs from the post-hoc architecture
review already on WorkforceTeam."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.auth import get_current_user
from app.core.schemas import BusinessRoleSchema, ConsultationSession
from app.services import consultation

router = APIRouter(prefix="/api/consultation", tags=["consultation"], dependencies=[Depends(get_current_user)])


@router.post("/start", response_model=ConsultationSession)
async def start_consultation(role: BusinessRoleSchema) -> ConsultationSession:
    return consultation.start_session(role)


@router.get("/{session_id}", response_model=ConsultationSession)
async def get_consultation(session_id: str) -> ConsultationSession:
    session = consultation.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Consultation session not found")
    return session


class ConsultationMessageRequest(BaseModel):
    message: str


@router.post("/{session_id}/message", response_model=ConsultationSession)
async def send_consultation_message(session_id: str, body: ConsultationMessageRequest) -> ConsultationSession:
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="message must not be empty")
    session = consultation.send_message(session_id, body.message)
    if session is None:
        raise HTTPException(status_code=404, detail="Consultation session not found or already resolved")
    return session


@router.post("/{session_id}/resolve", response_model=ConsultationSession)
async def resolve_consultation(session_id: str) -> ConsultationSession:
    session = consultation.resolve_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Consultation session not found")
    return session
