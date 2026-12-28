"""Developer assistant service: IDE integration, code analysis, Git, website testing/security, and Vercel."""

from __future__ import annotations

import difflib
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from google import genai
from playwright.sync_api import sync_playwright

from app.config import PROJECT_ROOT, get_gemini_api_key, settings
from app.database import add_control_log
from app.services.browser_service import validate_browser_url
from app.services.control_service import is_emergency_halted


class DeveloperServiceError(Exception):
    """Raised when a developer operation fails or lacks approval."""


@dataclass
class PendingCodeChange:
    proposal_id: str
    file_path: Path
    rel_path: str
    original_content: str
    proposed_content: str
    diff_text: str


_pending_code_changes: dict[str, PendingCodeChange] = {}


def _resolve_workspace_path(rel_path: str) -> Path:
    cleaned = rel_path.strip() or "."
    candidate = Path(cleaned)
    if not candidate.is_absolute():
        candidate = (PROJECT_ROOT / candidate).resolve()
    else:
        candidate = candidate.resolve()

    try:
        candidate.relative_to(PROJECT_ROOT.resolve())
    except ValueError as exc:
        raise DeveloperServiceError(
            "Path must remain inside the TIGER project workspace."
        ) from exc
    return candidate


def open_in_ide(ide: Literal["antigravity", "vscode"], rel_path: str = ".") -> dict[str, Any]:
    """Open a project folder in Antigravity or VS Code via local CLI/executable."""
    if is_emergency_halted():
        raise DeveloperServiceError("Blocked: Emergency Stop is active.")

    target = _resolve_workspace_path(rel_path)
    if not target.exists():
        raise DeveloperServiceError(f"Path not found: {rel_path}")

    local_app_data = os.getenv("LOCALAPPDATA", "")
    program_files = os.getenv("ProgramFiles", r"C:\Program Files")

    if ide == "antigravity":
        candidates = [
            str(Path(local_app_data) / "Programs" / "Antigravity" / "Antigravity.exe"),
            str(Path(program_files) / "Antigravity" / "Antigravity.exe"),
            "antigravity",
        ]
    else:
        candidates = [
            str(Path(local_app_data) / "Programs" / "Microsoft VS Code" / "Code.exe"),
            str(Path(program_files) / "Microsoft VS Code" / "Code.exe"),
            "code",
        ]

    exe: str | None = None
    for cand in candidates:
        if Path(cand).is_file():
            exe = cand
            break
        found = shutil.which(cand)
        if found:
            exe = found
            break

    if not exe:
        raise DeveloperServiceError(f"'{ide}' executable not found on this machine.")

    subprocess.Popen([exe, str(target)], shell=False)
    add_control_log(
        action_id=f"ide-{uuid.uuid4().hex[:8]}",
        tool_name=f"open_in_{ide}",
        arguments={"path": str(target)},
        risk_level="safe",
        status="executed",
        result_summary=f"Opened {target.name} in {ide}.",
    )
    return {
        "ide": ide,
        "executable": exe,
        "opened_path": str(target),
        "progress": [
            {"step": "Resolve IDE binary", "status": "done", "detail": exe},
            {"step": "Launch IDE with workspace", "status": "done", "detail": str(target)},
        ],
        "verified": True,
    }


def list_project_files(rel_path: str = ".") -> dict[str, Any]:
    target = _resolve_workspace_path(rel_path)
    if not target.is_dir():
        raise DeveloperServiceError(f"Not a directory: {rel_path}")

    ignore_names = {"node_modules", ".venv", ".git", "__pycache__", "dist", "dist-electron"}
    entries = []
    for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if item.name in ignore_names:
            continue
        entries.append(
            {
                "name": item.name,
                "rel_path": str(item.relative_to(PROJECT_ROOT.resolve())).replace("\\", "/"),
                "type": "dir" if item.is_dir() else "file",
                "size": item.stat().st_size if item.is_file() else 0,
            }
        )
    return {"directory": str(target), "entries": entries[:150]}


def read_project_file(rel_path: str) -> dict[str, Any]:
    target = _resolve_workspace_path(rel_path)
    if not target.is_file():
        raise DeveloperServiceError(f"File not found: {rel_path}")
    content = target.read_text(encoding="utf-8", errors="replace")
    return {
        "rel_path": str(target.relative_to(PROJECT_ROOT.resolve())).replace("\\", "/"),
        "lines": len(content.splitlines()),
        "content": content[:30000],
    }


def generate_dev_prompt(goal: str, context_files: list[str] | None = None) -> dict[str, Any]:
    files_note = ", ".join(context_files or []) or "none specified"
    prompt = (
        f"## Task Goal\n{goal.strip()}\n\n"
        f"## Target Project Files\n{files_note}\n\n"
        "## Implementation Requirements\n"
        "1. Follow existing modular patterns and TypeScript/Python typing.\n"
        "2. Add input validation and clear error handling.\n"
        "3. Never expose secrets or execute arbitrary shell commands.\n"
        "4. Write or update unit tests and verify with pytest / tsc."
    )
    return {"prompt": prompt}


def explain_code(rel_path: str) -> dict[str, Any]:
    file_info = read_project_file(rel_path)
    content = file_info["content"]

    api_key = get_gemini_api_key()
    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=(
                    f"Explain this file ({file_info['rel_path']}) concisely: purpose, key functions/classes, and security/data flow.\n\n"
                    f"```\n{content[:10000]}\n```"
                ),
            )
            if resp.text:
                return {"rel_path": file_info["rel_path"], "explanation": resp.text.strip(), "source": "gemini"}
        except Exception:
            pass

    lines = content.splitlines()
    defs = [l.strip() for l in lines if l.strip().startswith(("def ", "async def ", "class ", "export function ", "export interface "))][:15]
    summary = (
        f"File `{file_info['rel_path']}` has {file_info['lines']} lines.\n"
        f"Key symbols detected: {', '.join(defs) if defs else 'none'}."
    )
    return {"rel_path": file_info["rel_path"], "explanation": summary, "source": "static"}


def analyze_error(error_text: str, rel_path: str | None = None) -> dict[str, Any]:
    cleaned = error_text.strip()
    if not cleaned:
        raise DeveloperServiceError("Error text cannot be empty.")

    context_snippet = ""
    if rel_path:
        try:
            context_snippet = read_project_file(rel_path)["content"][:4000]
        except DeveloperServiceError:
            pass

    api_key = get_gemini_api_key()
    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=(
                    "Diagnose this developer error and suggest concrete fixes:\n"
                    f"{cleaned[:4000]}\n\n"
                    + (f"Related file ({rel_path}):\n{context_snippet}" if context_snippet else "")
                ),
            )
            if resp.text:
                return {"analysis": resp.text.strip(), "source": "gemini"}
        except Exception:
            pass

    return {
        "analysis": (
            f"Error received ({len(cleaned)} chars). Check the first traceback frame and "
            "verify imports, environment variables, and types in the referenced file."
        ),
        "source": "static",
    }


def propose_code_modification(
    rel_path: str,
    instruction: str,
    proposed_content: str | None = None,
) -> dict[str, Any]:
    """Analyze a project file and propose a diff-previewed modification (requires approval)."""
    if is_emergency_halted():
        raise DeveloperServiceError("Blocked: Emergency Stop is active.")

    target = _resolve_workspace_path(rel_path)
    original = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""

    new_content = proposed_content
    if new_content is None:
        api_key = get_gemini_api_key()
        if not api_key:
            raise DeveloperServiceError(
                "Provide proposed_content directly or configure GEMINI_API_KEY for AI code proposals."
            )
        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=(
                f"Modify file `{rel_path}` according to this instruction: {instruction}\n"
                "Return ONLY the complete updated file content with no markdown fences.\n\n"
                f"{original[:15000]}"
            ),
        )
        new_content = (resp.text or "").strip()
        if new_content.startswith("```"):
            lines = new_content.splitlines()
            new_content = "\n".join(lines[1:-1] if lines[-1].startswith("```") else lines[1:])

    diff_lines = list(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        )
    )
    diff_text = "".join(diff_lines) or "(no textual diff)"
    proposal_id = f"chg-{uuid.uuid4().hex[:10]}"
    _pending_code_changes[proposal_id] = PendingCodeChange(
        proposal_id=proposal_id,
        file_path=target,
        rel_path=rel_path,
        original_content=original,
        proposed_content=new_content,
        diff_text=diff_text,
    )
    return {
        "proposal_id": proposal_id,
        "rel_path": rel_path,
        "requires_confirmation": True,
        "diff": diff_text[:12000],
    }


def apply_code_modification(proposal_id: str, confirmed: bool = False) -> dict[str, Any]:
    """Overwrite a project file ONLY after explicit user confirmation."""
    if is_emergency_halted():
        raise DeveloperServiceError("Blocked: Emergency Stop is active.")
    if not confirmed:
        raise DeveloperServiceError(
            "Explicit user approval is required before overwriting project files."
        )

    pending = _pending_code_changes.pop(proposal_id, None)
    if not pending:
        raise DeveloperServiceError("Code proposal not found or expired.")

    pending.file_path.parent.mkdir(parents=True, exist_ok=True)
    pending.file_path.write_text(pending.proposed_content, encoding="utf-8")
    written_back = pending.file_path.read_text(encoding="utf-8")
    verified = written_back == pending.proposed_content

    add_control_log(
        action_id=proposal_id,
        tool_name="dev_apply_code_change",
        arguments={"rel_path": pending.rel_path},
        risk_level="destructive",
        status="executed",
        result_summary=f"Updated {pending.rel_path} (verified={verified}).",
    )

    return {
        "proposal_id": proposal_id,
        "rel_path": pending.rel_path,
        "verified": verified,
        "progress": [
            {"step": "Verify approval", "status": "done", "detail": "User confirmed"},
            {"step": "Write file", "status": "done", "detail": pending.rel_path},
            {"step": "Verify written content", "status": "done" if verified else "error", "detail": f"{len(written_back)} chars"},
        ],
    }


def _run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(PROJECT_ROOT),
        shell=False,
        capture_output=True,
        text=True,
        timeout=20,
    )


def get_git_status_and_diff() -> dict[str, Any]:
    branch = _run_git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    remotes = _run_git(["remote", "-v"]).stdout.strip()
    status_out = _run_git(["status", "--short"]).stdout.strip()
    diff_out = _run_git(["diff"]).stdout[:15000]
    log_out = _run_git(["log", "-n", "8", "--oneline"]).stdout.strip()
    return {
        "branch": branch,
        "remotes": remotes,
        "status": status_out,
        "diff": diff_out,
        "recent_commits": log_out.splitlines() if log_out else [],
    }


def git_commit_changes(message: str, confirmed: bool = False) -> dict[str, Any]:
    if is_emergency_halted():
        raise DeveloperServiceError("Blocked: Emergency Stop is active.")
    if not confirmed:
        raise DeveloperServiceError(
            "Explicit user approval is required before committing code."
        )
    cleaned_msg = message.strip()
    if not cleaned_msg:
        raise DeveloperServiceError("Commit message cannot be empty.")

    add_res = _run_git(["add", "-A"])
    if add_res.returncode != 0:
        raise DeveloperServiceError(f"git add failed: {add_res.stderr}")
    commit_res = _run_git(["commit", "-m", cleaned_msg])
    if commit_res.returncode != 0:
        raise DeveloperServiceError(
            f"git commit failed: {commit_res.stderr or commit_res.stdout}"
        )
    head_hash = _run_git(["rev-parse", "--short", "HEAD"]).stdout.strip()

    return {
        "commit": head_hash,
        "message": cleaned_msg,
        "verified": bool(head_hash),
        "progress": [
            {"step": "Stage changes (git add -A)", "status": "done", "detail": "OK"},
            {"step": "Commit (git commit)", "status": "done", "detail": head_hash},
        ],
    }


def git_push_changes(
    remote: str = "origin", branch: str = "main", confirmed: bool = False
) -> dict[str, Any]:
    if is_emergency_halted():
        raise DeveloperServiceError("Blocked: Emergency Stop is active.")
    if not confirmed:
        raise DeveloperServiceError(
            "Explicit user approval is required before pushing repositories."
        )
    push_res = _run_git(["push", remote.strip(), branch.strip()])
    if push_res.returncode != 0:
        raise DeveloperServiceError(
            f"git push failed: {push_res.stderr or push_res.stdout}"
        )
    return {
        "remote": remote,
        "branch": branch,
        "output": (push_res.stdout + push_res.stderr).strip(),
        "verified": True,
        "progress": [
            {"step": f"Push to {remote}/{branch}", "status": "done", "detail": "Pushed"},
        ],
    }


def test_website(url: str) -> dict[str, Any]:
    """Run structured Playwright website test (status, title, console errors, interactive elements)."""
    validated_url = validate_browser_url(url)
    console_errors: list[str] = []
    title = ""
    http_status = 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text)
            if msg.type == "error"
            else None,
        )
        resp = page.goto(validated_url, wait_until="domcontentloaded", timeout=15000)
        http_status = resp.status if resp else 0
        title = page.title()
        button_count = page.locator("button, a").count()
        browser.close()

    passed = (200 <= http_status < 400 or validated_url.startswith("file://")) and len(console_errors) == 0
    return {
        "url": validated_url,
        "http_status": http_status,
        "title": title,
        "interactive_elements": button_count,
        "console_errors": console_errors,
        "verified": passed,
        "progress": [
            {"step": "Navigate to URL", "status": "done", "detail": f"HTTP {http_status}"},
            {"step": "Check console errors", "status": "done" if not console_errors else "warn", "detail": f"{len(console_errors)} errors"},
        ],
    }


def security_review_website(url: str) -> dict[str, Any]:
    """Inspect HTTP security headers and basic web security posture."""
    validated_url = validate_browser_url(url)
    if validated_url.startswith("file://"):
        return {
            "url": validated_url,
            "findings": ["Local file:// URL — HTTP security headers do not apply."],
            "score": "N/A",
            "verified": True,
        }

    resp = httpx.get(validated_url, follow_redirects=True, timeout=12.0)
    headers = {k.lower(): v for k, v in resp.headers.items()}
    checks = {
        "https": validated_url.startswith("https://"),
        "content-security-policy": "content-security-policy" in headers,
        "strict-transport-security": "strict-transport-security" in headers,
        "x-content-type-options": headers.get("x-content-type-options", "").lower() == "nosniff",
        "x-frame-options": "x-frame-options" in headers,
        "referrer-policy": "referrer-policy" in headers,
    }
    findings = [
        f"Missing recommended security header or setting: {k}"
        for k, ok in checks.items()
        if not ok
    ]
    passed_count = sum(1 for ok in checks.values() if ok)
    return {
        "url": validated_url,
        "http_status": resp.status_code,
        "checks": checks,
        "findings": findings,
        "score": f"{passed_count}/{len(checks)}",
        "verified": True,
    }


def vercel_deploy_assist(
    confirmed: bool = False, production: bool = True
) -> dict[str, Any]:
    """Check Vercel CLI readiness and deploy ONLY after explicit user confirmation."""
    if is_emergency_halted():
        raise DeveloperServiceError("Blocked: Emergency Stop is active.")

    vercel_exe = shutil.which("vercel")
    pkg_exists = (PROJECT_ROOT / "package.json").is_file()

    if not confirmed:
        return {
            "ready": bool(vercel_exe and pkg_exists),
            "vercel_cli_installed": bool(vercel_exe),
            "package_json_present": pkg_exists,
            "requires_confirmation": True,
            "message": (
                "Explicit user approval is required before deploying to Vercel."
            ),
        }

    if not vercel_exe:
        raise DeveloperServiceError(
            "Vercel CLI ('vercel') is not installed. Install with 'npm i -g vercel' and run 'vercel login'."
        )

    args = [vercel_exe, "--prod", "--yes"] if production else [vercel_exe, "--yes"]
    res = subprocess.run(
        args,
        cwd=str(PROJECT_ROOT),
        shell=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if res.returncode != 0:
        raise DeveloperServiceError(
            f"Vercel deployment failed: {res.stderr or res.stdout}"
        )

    return {
        "deployed": True,
        "production": production,
        "output": (res.stdout + res.stderr).strip(),
        "verified": True,
        "progress": [
            {"step": "Verify Vercel CLI", "status": "done", "detail": vercel_exe},
            {"step": "Deploy project", "status": "done", "detail": "Success"},
        ],
    }
