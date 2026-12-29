"""Professional Email Agent API routes for TIGER AI."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.email_db import (
    delete_contact,
    get_signature,
    list_contacts,
    list_email_activity,
    list_email_drafts,
    list_templates,
    save_email_draft,
    update_email_draft,
    update_signature,
    upsert_contact,
)
from app.security import verify_local_request
from app.services.email_service import (
    EmailServiceError,
    approve_and_send_email,
    compose_ai_email,
    connect_gmail,
    disconnect_gmail,
    get_gmail_status,
    handle_email_voice_command,
    list_inbox_emails,
)

router = APIRouter(prefix="/api/email", tags=["email"])


class ComposeRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    to_addr: str = ""
    cc_addr: str = ""
    bcc_addr: str = ""
    category: str | None = None
    scheduled_at: str = ""
    attachments: list[str] = Field(default_factory=list)


class DraftUpdateRequest(BaseModel):
    to_addr: str | None = None
    cc_addr: str | None = None
    bcc_addr: str | None = None
    subject: str | None = None
    body: str | None = None
    attachments: list[str] | None = None
    scheduled_at: str | None = None
    status: str | None = None


class ApproveSendRequest(BaseModel):
    confirmed: bool = False
    approval_hash: str = ""


class VoiceCommandRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=2000)
    active_draft_id: int | None = None
    active_approval_hash: str = ""


class ContactCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=3, max_length=200)
    company: str = ""
    role: str = ""
    notes: str = ""


class SignatureUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    role: str = Field(..., min_length=1, max_length=120)
    phone: str = ""
    website: str = ""
    linkedin: str = ""
    github: str = ""


@router.get("/status", dependencies=[Depends(verify_local_request)])
async def email_status_route() -> dict[str, Any]:
    gmail = await run_in_threadpool(get_gmail_status)
    return {
        "gmail": gmail,
        "signature": get_signature(),
        "contacts": list_contacts(),
        "templates": list_templates(),
        "drafts": list_email_drafts(),
        "activity": list_email_activity(),
    }


@router.post("/connect", dependencies=[Depends(verify_local_request)])
async def connect_gmail_route() -> dict[str, Any]:
    try:
        return await run_in_threadpool(connect_gmail)
    except EmailServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/disconnect", dependencies=[Depends(verify_local_request)])
def disconnect_gmail_route() -> dict[str, Any]:
    return disconnect_gmail()


@router.get("/inbox", dependencies=[Depends(verify_local_request)])
async def inbox_route(
    unread_only: bool = Query(default=False),
    max_results: int = Query(default=12, ge=1, le=50),
) -> dict[str, Any]:
    try:
        return await run_in_threadpool(list_inbox_emails, unread_only, max_results)
    except EmailServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/compose", dependencies=[Depends(verify_local_request)])
async def compose_route(req: ComposeRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            compose_ai_email,
            req.prompt,
            to_addr=req.to_addr,
            cc_addr=req.cc_addr,
            bcc_addr=req.bcc_addr,
            category=req.category,
            scheduled_at=req.scheduled_at,
            attachments=req.attachments,
        )
    except EmailServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/drafts", dependencies=[Depends(verify_local_request)])
def create_manual_draft_route(req: DraftUpdateRequest) -> dict[str, Any]:
    draft = save_email_draft(
        to_addr=req.to_addr or "",
        cc_addr=req.cc_addr or "",
        bcc_addr=req.bcc_addr or "",
        subject=req.subject or "",
        body=req.body or "",
        attachments=req.attachments or [],
        scheduled_at=req.scheduled_at or "",
        status=req.status or "draft",
    )
    return {"draft": draft}


@router.put("/drafts/{draft_id}", dependencies=[Depends(verify_local_request)])
def update_draft_route(draft_id: int, req: DraftUpdateRequest) -> dict[str, Any]:
    updated = update_email_draft(
        draft_id,
        to_addr=req.to_addr,
        cc_addr=req.cc_addr,
        bcc_addr=req.bcc_addr,
        subject=req.subject,
        body=req.body,
        attachments=req.attachments,
        scheduled_at=req.scheduled_at,
        status=req.status,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Draft not found.")
    return {"draft": updated}


@router.post("/drafts/{draft_id}/send", dependencies=[Depends(verify_local_request)])
async def approve_send_route(draft_id: int, req: ApproveSendRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            approve_and_send_email,
            draft_id,
            confirmed=req.confirmed,
            approval_hash=req.approval_hash,
        )
    except EmailServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/voice-command", dependencies=[Depends(verify_local_request)])
async def email_voice_command_route(req: VoiceCommandRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            handle_email_voice_command,
            req.command,
            active_draft_id=req.active_draft_id,
            active_approval_hash=req.active_approval_hash,
        )
    except EmailServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/contacts", dependencies=[Depends(verify_local_request)])
def add_contact_route(req: ContactCreateRequest) -> dict[str, Any]:
    return {"contact": upsert_contact(**req.model_dump())}


@router.delete("/contacts/{contact_id}", dependencies=[Depends(verify_local_request)])
def delete_contact_route(contact_id: int) -> dict[str, Any]:
    if not delete_contact(contact_id):
        raise HTTPException(status_code=404, detail="Contact not found.")
    return {"deleted": True}


@router.put("/signature", dependencies=[Depends(verify_local_request)])
def update_signature_route(req: SignatureUpdateRequest) -> dict[str, Any]:
    return {"signature": update_signature(**req.model_dump())}
