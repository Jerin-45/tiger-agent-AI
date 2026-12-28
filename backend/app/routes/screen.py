"""Screen understanding (OCR, UIA, Gemini Vision) and Playwright browser routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.config import PROJECT_ROOT
from app.security import verify_local_request
from app.services.browser_service import execute_browser_task, plan_browser_task
from app.services.control_service import ControlServiceError
from app.services.screen_service import analyze_screen

router = APIRouter(prefix="/api/screen", tags=["screen"])


class ScreenAnalyzeRequest(BaseModel):
    question: str = Field(
        default="Analyze what is on the screen, identify any errors, explain them, and suggest solutions.",
        min_length=1,
        max_length=1000,
    )
    image_path: str | None = Field(default=None, max_length=300)
    cloud_vision_approved: bool = False


class BrowserPlanRequest(BaseModel):
    goal: str = Field(..., min_length=1, max_length=1000)
    start_url: str = Field(..., min_length=1, max_length=500)
    steps: list[dict[str, Any]] | None = None


class BrowserExecuteRequest(BaseModel):
    plan_id: str = Field(..., min_length=4, max_length=64)
    confirmed: bool = False


@router.post("/analyze", dependencies=[Depends(verify_local_request)])
async def analyze_screen_endpoint(request: ScreenAnalyzeRequest) -> dict[str, Any]:
    """Capture/load screenshot, extract redacted OCR + UIA tree, and optionally run Gemini Vision."""
    resolved_image: Path | None = None
    if request.image_path:
        candidate = Path(request.image_path)
        if not candidate.is_absolute():
            candidate = (PROJECT_ROOT / candidate).resolve()
        else:
            candidate = candidate.resolve()
        try:
            candidate.relative_to(PROJECT_ROOT.resolve())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="image_path must be inside the TIGER workspace.",
            ) from exc
        resolved_image = candidate

    try:
        return await run_in_threadpool(
            analyze_screen,
            request.question,
            resolved_image,
            request.cloud_vision_approved,
        )
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/browser/plan", dependencies=[Depends(verify_local_request)])
async def browser_plan_endpoint(request: BrowserPlanRequest) -> dict[str, Any]:
    """Plan a structured Playwright browser task using accessibility locators."""
    try:
        return await run_in_threadpool(
            plan_browser_task,
            request.goal,
            request.start_url,
            request.steps,
        )
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/browser/execute", dependencies=[Depends(verify_local_request)])
async def browser_execute_endpoint(request: BrowserExecuteRequest) -> dict[str, Any]:
    """Execute and verify a confirmed Playwright browser task."""
    try:
        return await run_in_threadpool(
            execute_browser_task,
            request.plan_id,
            request.confirmed,
        )
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
