"""Freelancing business management API routes for TIGER AI."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.freelance_db import (
    approve_followup_message,
    create_client,
    create_followup_draft,
    create_project,
    delete_client,
    get_deadline_reminders,
    get_revenue_dashboard,
    list_clients,
    list_followups,
    list_invoices,
    list_leads,
    list_projects,
    list_proposals,
    list_quotations,
    record_payment,
    save_quotation,
    update_project_status,
)
from app.security import verify_local_request
from app.services.freelance_service import (
    FreelanceServiceError,
    generate_daily_business_report,
    generate_pdf_invoice,
    generate_proposal,
    handle_freelance_nl,
    research_public_leads,
)

router = APIRouter(prefix="/api/freelance", tags=["freelance"])


class ClientCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    company: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    notes: str = ""


class LeadResearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=120)
    location: str = "India"
    limit: int = Field(default=5, ge=1, le=15)


class ProjectCreate(BaseModel):
    client_id: int
    title: str = Field(..., min_length=1, max_length=160)
    deadline: str = Field(..., min_length=8, max_length=20)
    budget_inr: float = Field(default=0.0, ge=0)
    description: str = ""


class ProjectStatusUpdate(BaseModel):
    status: Literal["active", "pending", "completed"]


class ProposalCreate(BaseModel):
    client_id: int
    project_title: str = Field(..., min_length=1, max_length=160)
    scope: str = ""
    proposed_inr: float = Field(..., ge=0)


class LineItem(BaseModel):
    description: str = Field(..., min_length=1, max_length=200)
    quantity: float = Field(default=1.0, gt=0)
    unit_price_inr: float = Field(..., ge=0)


class QuotationCreate(BaseModel):
    client_id: int
    items: list[LineItem] = Field(..., min_length=1)
    gst_percent: float = Field(default=18.0, ge=0, le=50)
    valid_until: str = ""


class InvoiceCreate(BaseModel):
    client_id: int
    project_id: int | None = None
    items: list[LineItem] = Field(..., min_length=1)
    due_date: str = Field(..., min_length=8, max_length=20)
    gst_percent: float = Field(default=18.0, ge=0, le=50)


class PaymentCreate(BaseModel):
    amount_inr: float = Field(..., gt=0)
    payment_date: str = ""
    method: str = "UPI"
    reference: str = ""


class FollowupCreate(BaseModel):
    client_id: int
    subject: str = Field(..., min_length=1, max_length=200)
    message_body: str = Field(..., min_length=1, max_length=4000)
    channel: Literal["email", "whatsapp"] = "email"


class FollowupApprove(BaseModel):
    confirmed: bool = False


class NLCommandRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)


@router.get("/dashboard", dependencies=[Depends(verify_local_request)])
def freelance_dashboard() -> dict[str, Any]:
    return {
        "revenue": get_revenue_dashboard(),
        "daily_report": generate_daily_business_report(),
    }


@router.get("/clients", dependencies=[Depends(verify_local_request)])
def get_clients_route() -> dict[str, Any]:
    return {"clients": list_clients()}


@router.post("/clients", dependencies=[Depends(verify_local_request)])
def create_client_route(req: ClientCreate) -> dict[str, Any]:
    return {"client": create_client(**req.model_dump())}


@router.delete("/clients/{client_id}", dependencies=[Depends(verify_local_request)])
def delete_client_route(client_id: int) -> dict[str, Any]:
    if not delete_client(client_id):
        raise HTTPException(status_code=404, detail="Client not found.")
    return {"deleted": True}


@router.get("/leads", dependencies=[Depends(verify_local_request)])
def get_leads_route() -> dict[str, Any]:
    return {"leads": list_leads()}


@router.post("/leads/research", dependencies=[Depends(verify_local_request)])
async def research_leads_route(req: LeadResearchRequest) -> dict[str, Any]:
    try:
        leads = await run_in_threadpool(
            research_public_leads, req.query, req.location, req.limit
        )
        return {"leads": leads}
    except FreelanceServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects", dependencies=[Depends(verify_local_request)])
def get_projects_route() -> dict[str, Any]:
    return {"projects": list_projects()}


@router.post("/projects", dependencies=[Depends(verify_local_request)])
def create_project_route(req: ProjectCreate) -> dict[str, Any]:
    try:
        return {"project": create_project(**req.model_dump())}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/projects/{project_id}", dependencies=[Depends(verify_local_request)])
def update_project_route(project_id: int, req: ProjectStatusUpdate) -> dict[str, Any]:
    updated = update_project_status(project_id, req.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"project": updated}


@router.get("/reminders", dependencies=[Depends(verify_local_request)])
def get_reminders_route(within_days: int = Query(default=7, ge=1, le=90)) -> dict[str, Any]:
    return {"reminders": get_deadline_reminders(within_days=within_days)}


@router.get("/proposals", dependencies=[Depends(verify_local_request)])
def get_proposals_route() -> dict[str, Any]:
    return {"proposals": list_proposals()}


@router.post("/proposals", dependencies=[Depends(verify_local_request)])
async def create_proposal_route(req: ProposalCreate) -> dict[str, Any]:
    try:
        proposal = await run_in_threadpool(
            generate_proposal,
            req.client_id,
            req.project_title,
            req.scope,
            req.proposed_inr,
        )
        return {"proposal": proposal}
    except FreelanceServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/quotations", dependencies=[Depends(verify_local_request)])
def get_quotations_route() -> dict[str, Any]:
    return {"quotations": list_quotations()}


@router.post("/quotations", dependencies=[Depends(verify_local_request)])
def create_quotation_route(req: QuotationCreate) -> dict[str, Any]:
    try:
        quote = save_quotation(
            client_id=req.client_id,
            items=[i.model_dump() for i in req.items],
            gst_percent=req.gst_percent,
            valid_until=req.valid_until,
        )
        return {"quotation": quote}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/invoices", dependencies=[Depends(verify_local_request)])
def get_invoices_route() -> dict[str, Any]:
    return {"invoices": list_invoices()}


@router.post("/invoices", dependencies=[Depends(verify_local_request)])
async def create_invoice_route(req: InvoiceCreate) -> dict[str, Any]:
    try:
        inv = await run_in_threadpool(
            generate_pdf_invoice,
            req.client_id,
            [i.model_dump() for i in req.items],
            req.due_date,
            req.gst_percent,
            req.project_id,
        )
        return {"invoice": inv}
    except (FreelanceServiceError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/invoices/{invoice_id}/pay", dependencies=[Depends(verify_local_request)])
def pay_invoice_route(invoice_id: int, req: PaymentCreate) -> dict[str, Any]:
    try:
        inv = record_payment(
            invoice_id=invoice_id,
            amount_inr=req.amount_inr,
            payment_date=req.payment_date,
            method=req.method,
            reference=req.reference,
        )
        return {"invoice": inv}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/followups", dependencies=[Depends(verify_local_request)])
def get_followups_route() -> dict[str, Any]:
    return {"followups": list_followups()}


@router.post("/followups", dependencies=[Depends(verify_local_request)])
def create_followup_route(req: FollowupCreate) -> dict[str, Any]:
    return {"followup": create_followup_draft(**req.model_dump())}


@router.post("/followups/{followup_id}/approve", dependencies=[Depends(verify_local_request)])
def approve_followup_route(followup_id: int, req: FollowupApprove) -> dict[str, Any]:
    try:
        return {"followup": approve_followup_message(followup_id, req.confirmed)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/nl", dependencies=[Depends(verify_local_request)])
async def freelance_nl_route(req: NLCommandRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(handle_freelance_nl, req.prompt)
    except FreelanceServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
