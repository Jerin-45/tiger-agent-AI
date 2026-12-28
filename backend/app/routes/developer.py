"""Developer Assistant API routes for TIGER AI."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.security import verify_local_request
from app.services.developer_service import (
    DeveloperServiceError,
    analyze_error,
    apply_code_modification,
    explain_code,
    generate_dev_prompt,
    get_git_status_and_diff,
    git_commit_changes,
    git_push_changes,
    list_project_files,
    open_in_ide,
    propose_code_modification,
    read_project_file,
    security_review_website,
    test_website,
    vercel_deploy_assist,
)

router = APIRouter(prefix="/api/developer", tags=["developer"])


class OpenIDERequest(BaseModel):
    ide: Literal["antigravity", "vscode"]
    path: str = "."


class PromptGenRequest(BaseModel):
    goal: str = Field(..., min_length=1, max_length=1000)
    context_files: list[str] = Field(default_factory=list)


class ErrorAnalyzeRequest(BaseModel):
    error_text: str = Field(..., min_length=1, max_length=10000)
    rel_path: str | None = None


class ProposeChangeRequest(BaseModel):
    rel_path: str = Field(..., min_length=1, max_length=300)
    instruction: str = Field(..., min_length=1, max_length=1000)
    proposed_content: str | None = None


class ApplyChangeRequest(BaseModel):
    proposal_id: str = Field(..., min_length=4, max_length=64)
    confirmed: bool = False


class GitCommitRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=300)
    confirmed: bool = False


class GitPushRequest(BaseModel):
    remote: str = "origin"
    branch: str = "main"
    confirmed: bool = False


class WebsiteRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=500)


class VercelDeployRequest(BaseModel):
    confirmed: bool = False
    production: bool = True


@router.post("/ide/open", dependencies=[Depends(verify_local_request)])
def open_ide_route(req: OpenIDERequest) -> dict[str, Any]:
    try:
        return open_in_ide(req.ide, req.path)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/files", dependencies=[Depends(verify_local_request)])
def list_files_route(path: str = Query(default=".")) -> dict[str, Any]:
    try:
        return list_project_files(path)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/files/read", dependencies=[Depends(verify_local_request)])
def read_file_route(path: str = Query(..., min_length=1)) -> dict[str, Any]:
    try:
        return read_project_file(path)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/prompt", dependencies=[Depends(verify_local_request)])
def prompt_route(req: PromptGenRequest) -> dict[str, Any]:
    return generate_dev_prompt(req.goal, req.context_files)


@router.get("/explain", dependencies=[Depends(verify_local_request)])
async def explain_route(path: str = Query(..., min_length=1)) -> dict[str, Any]:
    try:
        return await run_in_threadpool(explain_code, path)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/error-analysis", dependencies=[Depends(verify_local_request)])
async def error_analysis_route(req: ErrorAnalyzeRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(analyze_error, req.error_text, req.rel_path)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/files/propose", dependencies=[Depends(verify_local_request)])
async def propose_change_route(req: ProposeChangeRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            propose_code_modification, req.rel_path, req.instruction, req.proposed_content
        )
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/files/apply", dependencies=[Depends(verify_local_request)])
def apply_change_route(req: ApplyChangeRequest) -> dict[str, Any]:
    try:
        return apply_code_modification(req.proposal_id, req.confirmed)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/git/status", dependencies=[Depends(verify_local_request)])
async def git_status_route() -> dict[str, Any]:
    return await run_in_threadpool(get_git_status_and_diff)


@router.post("/git/commit", dependencies=[Depends(verify_local_request)])
async def git_commit_route(req: GitCommitRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(git_commit_changes, req.message, req.confirmed)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/git/push", dependencies=[Depends(verify_local_request)])
async def git_push_route(req: GitPushRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(git_push_changes, req.remote, req.branch, req.confirmed)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/website/test", dependencies=[Depends(verify_local_request)])
async def website_test_route(req: WebsiteRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(test_website, req.url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/website/security", dependencies=[Depends(verify_local_request)])
async def website_security_route(req: WebsiteRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(security_review_website, req.url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/deploy/vercel", dependencies=[Depends(verify_local_request)])
async def vercel_deploy_route(req: VercelDeployRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(vercel_deploy_assist, req.confirmed, req.production)
    except DeveloperServiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
