"""Secure, structured Windows computer control service for TIGER AI."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import pyautogui
from pydantic import BaseModel, Field, ValidationError
from pywinauto import Application, Desktop

from app.config import DATA_DIR, PROJECT_ROOT
from app.database import (
    add_control_log,
    create_memory_item,
    get_control_permissions,
    set_control_permission,
)

pyautogui.FAILSAFE = True

ToolName = Literal[
    "open_app",
    "open_folder",
    "mouse_action",
    "keyboard_action",
    "type_text",
    "capture_screenshot",
    "read_system_info",
    "manage_file",
    "run_terminal_command",
]

RiskLevel = Literal["safe", "sensitive", "destructive"]

APPROVED_FILE_SANDBOX = (DATA_DIR / "approved_files").resolve()
SCREENSHOTS_DIR = (DATA_DIR / "screenshots").resolve()

APPROVED_READ_ROOTS: list[Path] = [
    PROJECT_ROOT.resolve(),
    APPROVED_FILE_SANDBOX,
    (Path.home() / "Desktop").resolve(),
    (Path.home() / "Documents").resolve(),
    (Path.home() / "Downloads").resolve(),
]

FOLDER_ALIASES: dict[str, Path] = {
    "workspace": PROJECT_ROOT.resolve(),
    "tiger": PROJECT_ROOT.resolve(),
    "approved_files": APPROVED_FILE_SANDBOX,
    "screenshots": SCREENSHOTS_DIR,
    "desktop": (Path.home() / "Desktop").resolve(),
    "documents": (Path.home() / "Documents").resolve(),
    "downloads": (Path.home() / "Downloads").resolve(),
}

ALLOWED_KEYS: set[str] = {
    "enter",
    "return",
    "tab",
    "esc",
    "escape",
    "space",
    "backspace",
    "delete",
    "up",
    "down",
    "left",
    "right",
    "home",
    "end",
    "pageup",
    "pagedown",
    "ctrl",
    "alt",
    "shift",
    "win",
    *{chr(c) for c in range(ord("a"), ord("z") + 1)},
    *{str(d) for d in range(10)},
    *{f"f{i}" for i in range(1, 13)},
}

# Strict allowlist of non-arbitrary terminal commands (never shell=True)
ALLOWLISTED_TERMINAL_COMMANDS: dict[str, list[str]] = {
    "whoami": ["whoami"],
    "hostname": ["hostname"],
    "python --version": [sys.executable, "--version"],
    "node --version": ["node", "--version"],
    "npm --version": ["npm", "--version"],
    "git status": ["git", "status", "--short"],
    "git branch": ["git", "branch"],
    "ipconfig": ["ipconfig"],
    "tasklist": ["tasklist", "/NH"],
}

SHELL_METACHARACTERS = set(";&|><$`\n\r")

PERMISSION_MAP: dict[str, str] = {
    "open_app": "allow_apps",
    "open_folder": "allow_folders",
    "mouse_action": "allow_input",
    "keyboard_action": "allow_input",
    "type_text": "allow_input",
    "capture_screenshot": "allow_screenshots",
    "manage_file": "allow_files",
    "run_terminal_command": "allow_terminal",
    "screen_cloud_vision": "allow_cloud_vision",
    "browser_task": "allow_browser",
    "camera_capture": "allow_camera_capture",
}


class OpenAppArgs(BaseModel):
    app_name: Literal[
        "camera",
        "whatsapp",
        "chrome",
        "edge",
        "calculator",
        "notepad",
        "explorer",
        "antigravity",
        "vscode",
        "settings",
        "word",
        "excel",
        "powerpoint",
        "paint",
    ]


APP_DISPLAY_NAMES: dict[str, str] = {
    "camera": "Windows Camera",
    "whatsapp": "WhatsApp",
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "calculator": "Calculator",
    "notepad": "Notepad",
    "explorer": "File Explorer",
    "antigravity": "Antigravity IDE",
    "vscode": "Visual Studio Code",
    "settings": "Windows Settings",
    "word": "Microsoft Word",
    "excel": "Microsoft Excel",
    "powerpoint": "Microsoft PowerPoint",
    "paint": "Paint",
}

APP_PROCESS_NAMES: dict[str, list[str]] = {
    "camera": ["WindowsCamera"],
    "whatsapp": ["WhatsApp", "WhatsApp.Root"],
    "chrome": ["chrome"],
    "edge": ["msedge"],
    "calculator": ["CalculatorApp", "calc"],
    "notepad": ["Notepad", "notepad"],
    "explorer": ["explorer"],
    "antigravity": ["Antigravity"],
    "vscode": ["Code"],
    "settings": ["SystemSettings"],
    "word": ["WINWORD"],
    "excel": ["EXCEL"],
    "powerpoint": ["POWERPNT"],
    "paint": ["mspaint"],
}


class OpenFolderArgs(BaseModel):
    folder_path: str = Field(..., min_length=1, max_length=300)


class MouseActionArgs(BaseModel):
    action: Literal["move", "click", "double_click", "right_click", "scroll"]
    x: int | None = Field(default=None, ge=0, le=10000)
    y: int | None = Field(default=None, ge=0, le=10000)
    clicks: int = Field(default=0, ge=-2000, le=2000)


class KeyboardActionArgs(BaseModel):
    action: Literal["press", "hotkey"]
    keys: list[str] = Field(..., min_length=1, max_length=4)


class TypeTextArgs(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    interval: float = Field(default=0.02, ge=0.0, le=0.2)


class CaptureScreenshotArgs(BaseModel):
    filename: str | None = Field(default=None, max_length=120)


class ReadSystemInfoArgs(BaseModel):
    pass


class ManageFileArgs(BaseModel):
    operation: Literal["list", "read", "write", "delete"]
    path: str = Field(default=".", min_length=1, max_length=300)
    content: str | None = Field(default=None, max_length=50000)


class RunTerminalCommandArgs(BaseModel):
    command: str = Field(..., min_length=1, max_length=100)


TOOL_ARG_MODELS: dict[str, type[BaseModel]] = {
    "open_app": OpenAppArgs,
    "open_folder": OpenFolderArgs,
    "mouse_action": MouseActionArgs,
    "keyboard_action": KeyboardActionArgs,
    "type_text": TypeTextArgs,
    "capture_screenshot": CaptureScreenshotArgs,
    "read_system_info": ReadSystemInfoArgs,
    "manage_file": ManageFileArgs,
    "run_terminal_command": RunTerminalCommandArgs,
}


@dataclass
class PendingAction:
    action_id: str
    tool_name: ToolName
    arguments: dict[str, Any]
    risk_level: RiskLevel
    requires_confirmation: bool
    human_summary: str
    created_at: float


_emergency_halted: bool = False
_pending_actions: dict[str, PendingAction] = {}


class ControlServiceError(Exception):
    """Raised when a computer control request is invalid, blocked, or fails."""


def is_emergency_halted() -> bool:
    return _emergency_halted


def set_emergency_halt(halted: bool) -> bool:
    global _emergency_halted
    _emergency_halted = halted
    if halted:
        _pending_actions.clear()
    add_control_log(
        action_id=f"halt-{uuid.uuid4().hex[:8]}",
        tool_name="emergency_stop",
        arguments={"halted": halted},
        risk_level="sensitive",
        status="halted" if halted else "executed",
        result_summary=(
            "Emergency Stop activated; pending actions cleared."
            if halted
            else "Emergency Stop cleared."
        ),
    )
    return _emergency_halted


def _resolve_app_executable(app_name: str) -> str:
    """Resolve an allowlisted application URI, AppID, or executable path."""
    if app_name == "camera":
        return "microsoft.windows.camera:"
    if app_name == "settings":
        return "ms-settings:"

    local_app_data = os.getenv("LOCALAPPDATA", "")
    program_files = os.getenv("ProgramFiles", r"C:\Program Files")
    program_files_x86 = os.getenv("ProgramFiles(x86)", r"C:\Program Files (x86)")
    office_roots = [
        Path(program_files) / "Microsoft Office" / "root" / "Office16",
        Path(program_files_x86) / "Microsoft Office" / "root" / "Office16",
    ]

    candidates: dict[str, list[str]] = {
        "calculator": ["calc.exe"],
        "notepad": ["notepad.exe"],
        "explorer": ["explorer.exe"],
        "paint": ["mspaint.exe"],
        "chrome": [
            str(Path(program_files) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            str(Path(program_files_x86) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            str(Path(local_app_data) / "Google" / "Chrome" / "Application" / "chrome.exe"),
            "chrome",
        ],
        "edge": [
            str(Path(program_files_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
            str(Path(program_files) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
            "msedge",
        ],
        "antigravity": [
            str(Path(local_app_data) / "Programs" / "Antigravity" / "Antigravity.exe"),
            str(Path(program_files) / "Antigravity" / "Antigravity.exe"),
            "antigravity",
        ],
        "vscode": [
            str(Path(local_app_data) / "Programs" / "Microsoft VS Code" / "Code.exe"),
            str(Path(program_files) / "Microsoft VS Code" / "Code.exe"),
            "code",
        ],
        "word": [str(r / "WINWORD.EXE") for r in office_roots] + ["winword"],
        "excel": [str(r / "EXCEL.EXE") for r in office_roots] + ["excel"],
        "powerpoint": [str(r / "POWERPNT.EXE") for r in office_roots] + ["powerpnt"],
        "whatsapp": [str(Path(local_app_data) / "WhatsApp" / "WhatsApp.exe")],
    }

    for candidate in candidates.get(app_name, []):
        if Path(candidate).is_file():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found

    if app_name == "whatsapp":
        try:
            ps = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-StartApps | Where-Object { $_.Name -like '*WhatsApp*' } | Select-Object -First 1).AppID",
                ],
                shell=False,
                capture_output=True,
                text=True,
                timeout=6,
            )
            app_id = (ps.stdout or "").strip()
            if app_id:
                return f"shell:AppsFolder\\{app_id}"
        except Exception:
            pass

    if app_name in {"calculator", "notepad", "explorer", "paint"}:
        return candidates[app_name][0]

    display = APP_DISPLAY_NAMES.get(app_name, app_name)
    raise ControlServiceError(
        f"{display} is not installed or could not be found on this computer."
    )


def discover_installed_apps() -> dict[str, bool]:
    """Check which allowlisted applications are actually available on this machine."""
    availability: dict[str, bool] = {}
    for app_name in APP_DISPLAY_NAMES:
        try:
            _resolve_app_executable(app_name)
            availability[app_name] = True
        except ControlServiceError:
            availability[app_name] = False
    return availability


def _verify_app_running(app_name: str, timeout_s: float = 3.0) -> list[str]:
    """Verify via Windows tasklist/Get-Process that the launched app process exists."""
    expected = APP_PROCESS_NAMES.get(app_name, [])
    if not expected:
        return []
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            res = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                shell=False,
                capture_output=True,
                text=True,
                timeout=4,
            )
            lines = (res.stdout or "").splitlines()
            found = []
            for line in lines:
                proc_name = line.split(",")[0].strip('"').removesuffix(".exe")
                if any(proc_name.lower() == exp.lower() for exp in expected):
                    found.append(proc_name)
            if found:
                return sorted(set(found))
        except Exception:
            pass
        time.sleep(0.35)
    return []


def _is_within_roots(target: Path, roots: list[Path]) -> bool:
    resolved = target.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            continue
    return False


def _resolve_folder_path(raw_path: str) -> Path:
    cleaned = raw_path.strip()
    alias_key = cleaned.lower()
    if alias_key in FOLDER_ALIASES:
        target = FOLDER_ALIASES[alias_key]
        target.mkdir(parents=True, exist_ok=True)
        return target

    candidate = Path(cleaned)
    if not candidate.is_absolute():
        candidate = (PROJECT_ROOT / candidate).resolve()
    else:
        candidate = candidate.resolve()

    if not _is_within_roots(candidate, APPROVED_READ_ROOTS):
        raise ControlServiceError(
            "Folder path is outside approved directories "
            "(workspace, Desktop, Documents, Downloads)."
        )
    if not candidate.is_dir():
        raise ControlServiceError(f"Folder does not exist: {candidate}")
    return candidate


def _resolve_managed_file(raw_path: str, write_mode: bool) -> Path:
    APPROVED_FILE_SANDBOX.mkdir(parents=True, exist_ok=True)
    cleaned = raw_path.strip()
    candidate = Path(cleaned)
    if not candidate.is_absolute():
        candidate = (APPROVED_FILE_SANDBOX / candidate).resolve()
    else:
        candidate = candidate.resolve()

    if write_mode:
        if not _is_within_roots(candidate, [APPROVED_FILE_SANDBOX]):
            raise ControlServiceError(
                f"Write/delete operations are restricted to {APPROVED_FILE_SANDBOX}."
            )
    else:
        if not _is_within_roots(candidate, APPROVED_READ_ROOTS):
            raise ControlServiceError(
                "Read/list path is outside approved directories."
            )
    return candidate


def _normalize_terminal_command(raw_command: str) -> str:
    cleaned = " ".join(raw_command.strip().split())
    if any(ch in SHELL_METACHARACTERS for ch in cleaned):
        raise ControlServiceError(
            "Blocked: shell metacharacters are not permitted."
        )
    if cleaned not in ALLOWLISTED_TERMINAL_COMMANDS:
        raise ControlServiceError(
            f"Blocked: '{cleaned}' is not in the allowlisted terminal commands."
        )
    return cleaned


def _assess_risk(tool_name: ToolName, args: dict[str, Any]) -> tuple[RiskLevel, bool, str]:
    if tool_name == "read_system_info":
        return "safe", False, "Read OS, hardware, and active window information"
    if tool_name == "open_app":
        return "safe", False, f"Launch installed application '{args['app_name']}'"
    if tool_name == "open_folder":
        return "safe", False, f"Open approved folder '{args['folder_path']}'"
    if tool_name == "manage_file":
        op = args["operation"]
        if op in ("list", "read"):
            return "safe", False, f"{op.capitalize()} approved file '{args['path']}'"
        if op == "write":
            return (
                "sensitive",
                True,
                f"Write file '{args['path']}' inside approved sandbox",
            )
        return (
            "destructive",
            True,
            f"Delete file '{args['path']}' inside approved sandbox",
        )
    if tool_name == "capture_screenshot":
        return "sensitive", True, "Capture desktop screenshot to local storage"
    if tool_name == "mouse_action":
        return (
            "sensitive",
            True,
            f"Perform mouse '{args['action']}' at ({args.get('x')}, {args.get('y')})",
        )
    if tool_name == "keyboard_action":
        keys = "+".join(args["keys"])
        return "sensitive", True, f"Perform keyboard {args['action']} '{keys}'"
    if tool_name == "type_text":
        preview = args["text"][:40]
        return "sensitive", True, f"Type text via keyboard: '{preview}'"
    if tool_name == "run_terminal_command":
        return (
            "sensitive",
            True,
            f"Execute allowlisted terminal command: '{args['command']}'",
        )
    return "sensitive", True, f"Execute {tool_name}"


def _check_permission(tool_name: ToolName) -> tuple[bool, str | None]:
    perm_key = PERMISSION_MAP.get(tool_name)
    if not perm_key:
        return True, None
    perms = get_control_permissions()
    if not perms.get(perm_key, False):
        return False, f"Permission '{perm_key}' is currently disabled."
    return True, None


def preview_action(tool_name: ToolName, raw_arguments: dict[str, Any]) -> dict[str, Any]:
    """Validate tool call, check permissions, and return an action preview."""
    if _emergency_halted:
        raise ControlServiceError("Blocked: Emergency Stop is active.")

    model_cls = TOOL_ARG_MODELS.get(tool_name)
    if not model_cls:
        raise ControlServiceError(f"Unsupported tool: {tool_name}")

    try:
        validated = model_cls(**raw_arguments)
    except ValidationError as exc:
        raise ControlServiceError(f"Invalid arguments for {tool_name}: {exc}") from exc

    args = validated.model_dump()

    # Pre-validate domain rules so previews catch unsafe paths/commands early
    if tool_name == "open_folder":
        _resolve_folder_path(args["folder_path"])
    elif tool_name == "manage_file":
        _resolve_managed_file(
            args["path"], write_mode=args["operation"] in {"write", "delete"}
        )
    elif tool_name == "keyboard_action":
        invalid = [k for k in args["keys"] if k.lower() not in ALLOWED_KEYS]
        if invalid:
            raise ControlServiceError(f"Unsupported keyboard key(s): {invalid}")
    elif tool_name == "run_terminal_command":
        args["command"] = _normalize_terminal_command(args["command"])

    perm_ok, perm_reason = _check_permission(tool_name)
    risk_level, requires_confirmation, summary = _assess_risk(tool_name, args)

    action_id = uuid.uuid4().hex[:12]
    pending = PendingAction(
        action_id=action_id,
        tool_name=tool_name,
        arguments=args,
        risk_level=risk_level,
        requires_confirmation=requires_confirmation,
        human_summary=summary,
        created_at=time.time(),
    )
    _pending_actions[action_id] = pending

    add_control_log(
        action_id=action_id,
        tool_name=tool_name,
        arguments=args,
        risk_level=risk_level,
        status="previewed" if perm_ok else "blocked",
        result_summary=summary if perm_ok else (perm_reason or "Permission denied"),
    )

    return {
        "action_id": action_id,
        "tool_name": tool_name,
        "arguments": args,
        "risk_level": risk_level,
        "requires_confirmation": requires_confirmation,
        "human_summary": summary,
        "permission_ok": perm_ok,
        "permission_reason": perm_reason,
    }


def _execute_open_app(args: dict[str, Any]) -> dict[str, Any]:
    app_name = args["app_name"]
    display = APP_DISPLAY_NAMES.get(app_name, app_name)
    target = _resolve_app_executable(app_name)

    if target.endswith(":"):
        os.startfile(target)  # Windows registered URI scheme (e.g. microsoft.windows.camera:)
    elif target.startswith("shell:AppsFolder\\"):
        subprocess.Popen(["explorer.exe", target], shell=False)
    else:
        Application(backend="uia").start(target)

    running_procs = _verify_app_running(app_name, timeout_s=3.5)
    if not running_procs and app_name != "explorer":
        raise ControlServiceError(
            f"Attempted to launch {display} ({target}), but could not verify a running process."
        )

    return {
        "opened": app_name,
        "display_name": display,
        "target": target,
        "verified": True,
        "processes": running_procs or ["explorer"],
    }


def _execute_open_folder(args: dict[str, Any]) -> dict[str, Any]:
    folder = _resolve_folder_path(args["folder_path"])
    subprocess.Popen(["explorer.exe", str(folder)], shell=False)
    return {"opened_folder": str(folder)}


def _execute_mouse_action(args: dict[str, Any]) -> dict[str, Any]:
    action = args["action"]
    x, y = args.get("x"), args.get("y")
    if action == "move":
        if x is None or y is None:
            raise ControlServiceError("Mouse move requires x and y coordinates.")
        pyautogui.moveTo(x, y, duration=0.2)
    elif action == "click":
        pyautogui.click(x=x, y=y)
    elif action == "double_click":
        pyautogui.doubleClick(x=x, y=y)
    elif action == "right_click":
        pyautogui.rightClick(x=x, y=y)
    elif action == "scroll":
        pyautogui.scroll(args.get("clicks", 0), x=x, y=y)
    pos = pyautogui.position()
    return {"action": action, "position": {"x": pos.x, "y": pos.y}}


def _execute_keyboard_action(args: dict[str, Any]) -> dict[str, Any]:
    keys = [k.lower() for k in args["keys"]]
    if args["action"] == "press":
        for key in keys:
            pyautogui.press(key)
    else:
        pyautogui.hotkey(*keys)
    return {"action": args["action"], "keys": keys}


def _execute_type_text(args: dict[str, Any]) -> dict[str, Any]:
    pyautogui.write(args["text"], interval=args.get("interval", 0.02))
    return {"typed_length": len(args["text"])}


def _execute_capture_screenshot(args: dict[str, Any]) -> dict[str, Any]:
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    raw_name = (args.get("filename") or "").strip()
    safe_stem = (
        "".join(c for c in Path(raw_name).stem if c.isalnum() or c in "-_")
        if raw_name
        else f"tiger_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    )
    target = (SCREENSHOTS_DIR / f"{safe_stem}.png").resolve()
    image = pyautogui.screenshot()
    image.save(target)
    return {
        "path": str(target),
        "width": image.width,
        "height": image.height,
    }


def _execute_read_system_info(_: dict[str, Any]) -> dict[str, Any]:
    screen = pyautogui.size()
    try:
        top_windows = [
            w.window_text()
            for w in Desktop(backend="uia").windows()[:8]
            if w.window_text()
        ]
    except Exception:
        top_windows = []

    return {
        "os": platform.platform(),
        "hostname": platform.node(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "screen_size": {"width": screen.width, "height": screen.height},
        "visible_windows": top_windows,
    }


def _execute_manage_file(args: dict[str, Any]) -> dict[str, Any]:
    op = args["operation"]
    target = _resolve_managed_file(
        args["path"], write_mode=op in {"write", "delete"}
    )

    if op == "list":
        if not target.is_dir():
            raise ControlServiceError(f"Not a directory: {target}")
        entries = sorted(
            [
                {
                    "name": entry.name,
                    "type": "dir" if entry.is_dir() else "file",
                    "size": entry.stat().st_size if entry.is_file() else 0,
                }
                for entry in target.iterdir()
            ],
            key=lambda item: (item["type"], item["name"]),
        )
        return {"directory": str(target), "entries": entries[:100]}

    if op == "read":
        if not target.is_file():
            raise ControlServiceError(f"File not found: {target}")
        content = target.read_text(encoding="utf-8", errors="replace")
        return {"path": str(target), "content": content[:20000]}

    if op == "write":
        target.parent.mkdir(parents=True, exist_ok=True)
        content = args.get("content") or ""
        target.write_text(content, encoding="utf-8")
        return {"path": str(target), "bytes_written": len(content.encode("utf-8"))}

    if op == "delete":
        if not target.is_file():
            raise ControlServiceError(f"File not found: {target}")
        target.unlink()
        return {"deleted": str(target)}

    raise ControlServiceError(f"Unsupported file operation: {op}")


def _execute_run_terminal_command(args: dict[str, Any]) -> dict[str, Any]:
    cmd_key = _normalize_terminal_command(args["command"])
    argv = ALLOWLISTED_TERMINAL_COMMANDS[cmd_key]
    completed = subprocess.run(
        argv,
        cwd=str(PROJECT_ROOT),
        shell=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    return {
        "command": cmd_key,
        "returncode": completed.returncode,
        "stdout": completed.stdout[:8000],
        "stderr": completed.stderr[:2000],
    }


TOOL_EXECUTORS = {
    "open_app": _execute_open_app,
    "open_folder": _execute_open_folder,
    "mouse_action": _execute_mouse_action,
    "keyboard_action": _execute_keyboard_action,
    "type_text": _execute_type_text,
    "capture_screenshot": _execute_capture_screenshot,
    "read_system_info": _execute_read_system_info,
    "manage_file": _execute_manage_file,
    "run_terminal_command": _execute_run_terminal_command,
}


def execute_action(action_id: str, confirmed: bool = False) -> dict[str, Any]:
    """Execute a previously previewed action after permission and confirmation checks."""
    if _emergency_halted:
        raise ControlServiceError("Blocked: Emergency Stop is active.")

    pending = _pending_actions.get(action_id)
    if not pending:
        raise ControlServiceError(
            "Action preview expired or not found. Preview the action again."
        )

    perm_ok, perm_reason = _check_permission(pending.tool_name)
    if not perm_ok:
        add_control_log(
            action_id=action_id,
            tool_name=pending.tool_name,
            arguments=pending.arguments,
            risk_level=pending.risk_level,
            status="blocked",
            result_summary=perm_reason or "Permission disabled",
        )
        raise ControlServiceError(perm_reason or "Permission disabled.")

    if pending.requires_confirmation and not confirmed:
        add_control_log(
            action_id=action_id,
            tool_name=pending.tool_name,
            arguments=pending.arguments,
            risk_level=pending.risk_level,
            status="blocked",
            result_summary="Explicit user confirmation required before execution.",
        )
        raise ControlServiceError(
            "Confirmation required before executing sensitive or destructive action."
        )

    _pending_actions.pop(action_id, None)
    executor = TOOL_EXECUTORS[pending.tool_name]

    try:
        result = executor(pending.arguments)
        add_control_log(
            action_id=action_id,
            tool_name=pending.tool_name,
            arguments=pending.arguments,
            risk_level=pending.risk_level,
            status="executed",
            result_summary=pending.human_summary,
        )
        create_memory_item(
            category="execution_result",
            title=f"{pending.tool_name} ({action_id})",
            content=f"{pending.human_summary} -> {str(result)[:500]}",
            tags=pending.tool_name,
            status="completed",
        )
        return {
            "action_id": action_id,
            "tool_name": pending.tool_name,
            "status": "executed",
            "result": result,
        }
    except ControlServiceError as exc:
        add_control_log(
            action_id=action_id,
            tool_name=pending.tool_name,
            arguments=pending.arguments,
            risk_level=pending.risk_level,
            status="error",
            result_summary=str(exc),
        )
        raise
    except Exception as exc:
        msg = f"Execution failed ({type(exc).__name__}): {exc}"
        add_control_log(
            action_id=action_id,
            tool_name=pending.tool_name,
            arguments=pending.arguments,
            risk_level=pending.risk_level,
            status="error",
            result_summary=msg,
        )
        raise ControlServiceError(msg) from exc


def get_control_status() -> dict[str, Any]:
    """Return permissions, emergency stop state, and allowlists."""
    return {
        "emergency_halted": _emergency_halted,
        "permissions": get_control_permissions(),
        "approved_file_sandbox": str(APPROVED_FILE_SANDBOX),
        "screenshots_dir": str(SCREENSHOTS_DIR),
        "allowlisted_apps": list(APP_DISPLAY_NAMES.keys()),
        "allowlisted_commands": list(ALLOWLISTED_TERMINAL_COMMANDS.keys()),
        "folder_aliases": list(FOLDER_ALIASES.keys()),
    }


def update_permission(permission_key: str, enabled: bool) -> dict[str, bool]:
    if permission_key not in set(PERMISSION_MAP.values()):
        raise ControlServiceError(f"Unknown permission key: {permission_key}")
    return set_control_permission(permission_key, enabled)
