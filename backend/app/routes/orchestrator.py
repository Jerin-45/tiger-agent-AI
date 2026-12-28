"""Central LangGraph Multi-Agent Orchestrator API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.security import verify_local_request
from app.services.orchestrator_service import (
    cancel_orchestrator_task,
    get_orchestrator_status,
    resume_orchestrator_task,
    run_orchestrator_task,
)

router = APIRouter(prefix="/api/orchestrator", tags=["orchestrator"])


class OrchestratorRunRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)
    confirmed: bool = False
    max_steps: int = Field(default=6, ge=2, le=10)


class OrchestratorResumeRequest(BaseModel):
    confirmed: bool = True


@router.get("/status", dependencies=[Depends(verify_local_request)])
def orchestrator_status_route() -> dict[str, Any]:
    return get_orchestrator_status()


@router.post("/run", dependencies=[Depends(verify_local_request)])
async def orchestrator_run_route(req: OrchestratorRunRequest) -> dict[str, Any]:
    return await run_in_threadpool(
        run_orchestrator_task, req.prompt, req.confirmed, req.max_steps
    )


@router.post("/tasks/{task_id}/resume", dependencies=[Depends(verify_local_request)])
async def orchestrator_resume_route(
    task_id: str, req: OrchestratorResumeRequest
) -> dict[str, Any]:
    try:
        return await run_in_threadpool(resume_orchestrator_task, task_id, req.confirmed)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/cancel", dependencies=[Depends(verify_local_request)])
def orchestrator_cancel_route(task_id: str) -> dict[str, Any]:
    return cancel_orchestrator_task(task_id)
