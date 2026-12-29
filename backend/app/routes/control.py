"""Secure Computer Control API routes for TIGER AI."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.database import clear_control_logs, get_control_logs
from app.security import verify_local_request
from app.services.control_planner import handle_natural_command, plan_and_preview
from app.services.control_service import (
    ControlServiceError,
    ToolName,
    discover_installed_apps,
    execute_action,
    get_control_status,
    preview_action,
    set_emergency_halt,
    update_permission,
)

router = APIRouter(prefix="/api/control", tags=["control"])


class PlanRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)


class PreviewRequest(BaseModel):
    tool_name: ToolName
    arguments: dict[str, Any] = Field(default_factory=dict)


class ExecuteRequest(BaseModel):
    action_id: str = Field(..., min_length=4, max_length=64)
    confirmed: bool = False


class PermissionUpdateRequest(BaseModel):
    key: str = Field(..., min_length=3, max_length=64)
    enabled: bool


class EmergencyStopRequest(BaseModel):
    halted: bool


@router.get("/status", dependencies=[Depends(verify_local_request)])
def control_status() -> dict[str, Any]:
    """Return permissions, emergency stop state, and allowlists."""
    return get_control_status()


@router.get("/apps", dependencies=[Depends(verify_local_request)])
async def installed_apps_route() -> dict[str, Any]:
    """Discover which allowlisted Windows applications are installed."""
    apps = await run_in_threadpool(discover_installed_apps)
    return {"apps": apps}


@router.post("/command", dependencies=[Depends(verify_local_request)])
async def natural_command_route(request: PlanRequest) -> dict[str, Any]:
    """Intent -> tool -> permission -> execution -> verification pipeline."""
    try:
        return await run_in_threadpool(handle_natural_command, request.prompt)
    except ControlServiceError as exc:
        return {
            "handled_as_action": True,
            "status": "error",
            "verified": False,
            "message": str(exc),
        }


@router.post("/permissions", dependencies=[Depends(verify_local_request)])
def set_permission_endpoint(request: PermissionUpdateRequest) -> dict[str, Any]:
    """Toggle a computer control permission flag in SQLite."""
    try:
        perms = update_permission(request.key, request.enabled)
        return {"permissions": perms}
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/emergency-stop", dependencies=[Depends(verify_local_request)])
def emergency_stop_endpoint(request: EmergencyStopRequest) -> dict[str, bool]:
    """Activate or clear backend computer control emergency stop."""
    halted = set_emergency_halt(request.halted)
    return {"emergency_halted": halted}


@router.post("/plan", dependencies=[Depends(verify_local_request)])
async def plan_endpoint(request: PlanRequest) -> dict[str, Any]:
    """Convert natural language into a validated tool call preview."""
    try:
        return await run_in_threadpool(plan_and_preview, request.prompt)
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/preview", dependencies=[Depends(verify_local_request)])
def preview_endpoint(request: PreviewRequest) -> dict[str, Any]:
    """Validate and preview a structured computer control tool call."""
    try:
        return preview_action(request.tool_name, request.arguments)
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/execute", dependencies=[Depends(verify_local_request)])
async def execute_endpoint(request: ExecuteRequest) -> dict[str, Any]:
    """Execute a previewed action after confirmation and permission checks."""
    try:
        return await run_in_threadpool(
            execute_action, request.action_id, request.confirmed
        )
    except ControlServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/logs", dependencies=[Depends(verify_local_request)])
def read_logs(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    """Return computer control execution logs from SQLite."""
    return {"logs": get_control_logs(limit=limit)}


@router.delete("/logs", dependencies=[Depends(verify_local_request)])
def delete_logs() -> dict[str, int]:
    """Clear computer control execution logs."""
    return {"deleted": clear_control_logs()}
