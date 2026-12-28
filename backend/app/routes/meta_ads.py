"""Meta Marketing API routes for TIGER AI."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.meta_ads_db import (
    create_campaign_draft,
    list_ad_accounts,
    list_campaign_drafts,
    upsert_ad_account,
)
from app.security import verify_local_request
from app.services.meta_ads_service import (
    MetaAdsServiceError,
    generate_campaign_strategy,
    generate_client_performance_report,
    get_campaign_insights,
    get_meta_connection_status,
    modify_campaign_status,
    publish_campaign_draft,
    sync_authorized_ad_accounts,
    update_campaign_budget,
)

router = APIRouter(prefix="/api/meta-ads", tags=["meta-ads"])


class AdAccountCreate(BaseModel):
    account_id: str = Field(..., min_length=4, max_length=64)
    client_name: str = Field(..., min_length=1, max_length=120)
    currency: str = "INR"


class StrategyRequest(BaseModel):
    client_name: str = Field(..., min_length=1, max_length=120)
    product_or_service: str = Field(..., min_length=1, max_length=200)
    objective: str = "OUTCOME_LEADS"
    monthly_budget_inr: float = Field(default=15000.0, gt=0)
    target_location: str = "India"


class DraftCreate(BaseModel):
    ad_account_id: str = Field(..., min_length=4, max_length=64)
    name: str = Field(..., min_length=1, max_length=160)
    objective: str = "OUTCOME_LEADS"
    daily_budget_inr: float = Field(..., gt=0)
    audience: dict[str, Any] = Field(default_factory=dict)
    ad_copy: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequest(BaseModel):
    confirmed: bool = False


class BudgetUpdateRequest(BaseModel):
    daily_budget_inr: float = Field(..., gt=0)
    confirmed: bool = False


class StatusUpdateRequest(BaseModel):
    status: Literal["published", "paused"]
    confirmed: bool = False


@router.get("/status", dependencies=[Depends(verify_local_request)])
def meta_status_route() -> dict[str, Any]:
    return get_meta_connection_status()


@router.get("/accounts", dependencies=[Depends(verify_local_request)])
def list_accounts_route() -> dict[str, Any]:
    return {"accounts": list_ad_accounts()}


@router.post("/accounts", dependencies=[Depends(verify_local_request)])
def add_account_route(req: AdAccountCreate) -> dict[str, Any]:
    acc = upsert_ad_account(
        account_id=req.account_id,
        client_name=req.client_name,
        currency=req.currency,
        status="authorized",
        is_demo=req.account_id.startswith("act_demo"),
    )
    return {"account": acc}


@router.post("/accounts/sync", dependencies=[Depends(verify_local_request)])
async def sync_accounts_route() -> dict[str, Any]:
    try:
        return await run_in_threadpool(sync_authorized_ad_accounts)
    except MetaAdsServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/campaigns", dependencies=[Depends(verify_local_request)])
def list_campaigns_route(ad_account_id: str | None = Query(default=None)) -> dict[str, Any]:
    return {"campaigns": list_campaign_drafts(ad_account_id=ad_account_id)}


@router.post("/campaigns/strategy", dependencies=[Depends(verify_local_request)])
async def strategy_route(req: StrategyRequest) -> dict[str, Any]:
    return await run_in_threadpool(
        generate_campaign_strategy,
        req.client_name,
        req.product_or_service,
        req.objective,
        req.monthly_budget_inr,
        req.target_location,
    )


@router.post("/campaigns/draft", dependencies=[Depends(verify_local_request)])
def create_draft_route(req: DraftCreate) -> dict[str, Any]:
    draft = create_campaign_draft(
        ad_account_id=req.ad_account_id,
        name=req.name,
        objective=req.objective,
        daily_budget_inr=req.daily_budget_inr,
        audience=req.audience,
        ad_copy=req.ad_copy,
        is_demo=req.ad_account_id.startswith("act_demo"),
    )
    return {"campaign": draft}


@router.post("/campaigns/{draft_id}/publish", dependencies=[Depends(verify_local_request)])
async def publish_campaign_route(draft_id: int, req: ApprovalRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(publish_campaign_draft, draft_id, req.confirmed)
    except MetaAdsServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/campaigns/{draft_id}/budget", dependencies=[Depends(verify_local_request)])
def update_budget_route(draft_id: int, req: BudgetUpdateRequest) -> dict[str, Any]:
    try:
        return update_campaign_budget(draft_id, req.daily_budget_inr, req.confirmed)
    except MetaAdsServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/campaigns/{draft_id}/status", dependencies=[Depends(verify_local_request)])
def update_status_route(draft_id: int, req: StatusUpdateRequest) -> dict[str, Any]:
    try:
        return modify_campaign_status(draft_id, req.status, req.confirmed)
    except MetaAdsServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/insights/{ad_account_id}", dependencies=[Depends(verify_local_request)])
async def insights_route(ad_account_id: str) -> dict[str, Any]:
    try:
        return await run_in_threadpool(get_campaign_insights, ad_account_id)
    except MetaAdsServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/report/{ad_account_id}", dependencies=[Depends(verify_local_request)])
async def report_route(ad_account_id: str) -> dict[str, Any]:
    try:
        return await run_in_threadpool(generate_client_performance_report, ad_account_id)
    except MetaAdsServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
