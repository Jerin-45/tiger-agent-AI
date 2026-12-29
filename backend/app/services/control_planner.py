"""Intent detection, Gemini function calling, fuzzy/Tamil matching, and verified execution."""

from __future__ import annotations

import difflib
import re
from typing import Any

from google import genai
from google.genai import types

from app.config import get_gemini_api_key, settings
from app.services.control_service import (
    ALLOWLISTED_TERMINAL_COMMANDS,
    APP_DISPLAY_NAMES,
    ControlServiceError,
    ToolName,
    execute_action,
    preview_action,
)

APP_SYNONYMS: dict[str, str] = {
    "camera": "camera",
    "webcam": "camera",
    "cam": "camera",
    "கேமரா": "camera",
    "whatsapp": "whatsapp",
    "வாட்ஸ்அப்": "whatsapp",
    "chrome": "chrome",
    "google chrome": "chrome",
    "குரோம்": "chrome",
    "edge": "edge",
    "microsoft edge": "edge",
    "msedge": "edge",
    "எட்ஜ்": "edge",
    "calculator": "calculator",
    "calc": "calculator",
    "கால்குலேட்டர்": "calculator",
    "notepad": "notepad",
    "நோட்பேட்": "notepad",
    "explorer": "explorer",
    "file explorer": "explorer",
    "files": "explorer",
    "antigravity": "antigravity",
    "antigravity ide": "antigravity",
    "vscode": "vscode",
    "vs code": "vscode",
    "visual studio code": "vscode",
    "settings": "settings",
    "windows settings": "settings",
    "செட்டிங்ஸ்": "settings",
    "அமைப்புகள்": "settings",
    "word": "word",
    "microsoft word": "word",
    "winword": "word",
    "excel": "excel",
    "microsoft excel": "excel",
    "powerpoint": "powerpoint",
    "microsoft powerpoint": "powerpoint",
    "paint": "paint",
}

ACTION_VERBS = (
    "open",
    "launch",
    "start",
    "run",
    "take",
    "capture",
    "type",
    "read",
    "show",
    "list",
    "திற",
    "ஓபன்",
    "தொடங்கு",
    "எடு",
    "காட்டு",
)

GEMINI_TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="open_app",
        description="Open an installed Windows application (camera, whatsapp, chrome, edge, calculator, notepad, explorer, antigravity, vscode, settings, word, excel, powerpoint, paint).",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "app_name": types.Schema(
                    type=types.Type.STRING,
                    enum=list(APP_DISPLAY_NAMES.keys()),
                )
            },
            required=["app_name"],
        ),
    ),
    types.FunctionDeclaration(
        name="open_folder",
        description="Open an approved folder (workspace, desktop, documents, downloads).",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={"folder_path": types.Schema(type=types.Type.STRING)},
            required=["folder_path"],
        ),
    ),
    types.FunctionDeclaration(
        name="read_system_info",
        description="Read Windows OS, hardware, and screen information.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="capture_screenshot",
        description="Capture a screenshot of the desktop.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="type_text",
        description="Type text on the keyboard.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={"text": types.Schema(type=types.Type.STRING)},
            required=["text"],
        ),
    ),
    types.FunctionDeclaration(
        name="run_terminal_command",
        description="Execute an allowlisted terminal command.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "command": types.Schema(
                    type=types.Type.STRING,
                    enum=list(ALLOWLISTED_TERMINAL_COMMANDS.keys()),
                )
            },
            required=["command"],
        ),
    ),
]


def _fuzzy_match_app(text: str) -> str | None:
    lower = text.lower().strip()
    # Direct multi-word or single-word check
    for phrase, canonical in APP_SYNONYMS.items():
        if phrase in lower:
            return canonical

    # Strip action verbs and filler words, then fuzzy match against synonyms
    cleaned = re.sub(
        r"\b(open|launch|start|run|my|the|please|app|application|ide|microsoft|windows)\b",
        " ",
        lower,
    )
    tokens = [t for t in re.split(r"[\s,.;:!?]+", cleaned) if len(t) >= 3]
    synonym_keys = list(APP_SYNONYMS.keys())
    for tok in tokens:
        matches = difflib.get_close_matches(tok, synonym_keys, n=1, cutoff=0.72)
        if matches:
            return APP_SYNONYMS[matches[0]]
    return None


def _deterministic_plan(prompt: str) -> tuple[ToolName, dict[str, Any]] | None:
    lower = prompt.strip().lower()
    has_action_verb = any(v in lower for v in ACTION_VERBS)

    if "screenshot" in lower or "screen shot" in lower or "ஸ்கிரீன்ஷாட்" in lower:
        return "capture_screenshot", {}

    if "system info" in lower or "system information" in lower or "screen size" in lower:
        return "read_system_info", {}

    for alias in ("workspace", "tiger", "desktop", "documents", "downloads", "approved_files", "screenshots"):
        if alias in lower and ("open" in lower or "folder" in lower or "directory" in lower or "திற" in lower):
            return "open_folder", {"folder_path": alias}

    type_match = re.match(r"^(?:type|write\s+text)\s+(.+)$", prompt.strip(), re.IGNORECASE)
    if type_match:
        return "type_text", {"text": type_match.group(1).strip()}

    if "list" in lower and "file" in lower:
        return "manage_file", {"operation": "list", "path": "."}

    for cmd in ALLOWLISTED_TERMINAL_COMMANDS:
        if cmd in lower:
            return "run_terminal_command", {"command": cmd}

    if has_action_verb or lower in APP_SYNONYMS:
        matched_app = _fuzzy_match_app(lower)
        if matched_app:
            return "open_app", {"app_name": matched_app}

    return None


def _plan_with_gemini_function_calling(
    prompt: str,
) -> tuple[ToolName, dict[str, Any]] | None:
    api_key = get_gemini_api_key()
    if not api_key:
        return None

    try:
        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are TIGER AI's Windows Computer Control Router. "
                    "The user may speak in English or Tamil and may have minor spelling mistakes. "
                    "If the user wants to perform a computer action (like opening Camera, WhatsApp, Chrome, Edge, "
                    "Calculator, Notepad, Explorer, Antigravity, VS Code, Settings, Word, Excel, PowerPoint, "
                    "taking a screenshot, reading system info, opening a folder, typing text, or running an allowlisted command), "
                    "call the appropriate tool. If the user is only asking a general knowledge or conversational question, "
                    "DO NOT call any tool."
                ),
                tools=[types.Tool(function_declarations=GEMINI_TOOL_DECLARATIONS)],
            ),
        )
        for cand in resp.candidates or []:
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", []) or []:
                fc = getattr(part, "function_call", None)
                if fc and getattr(fc, "name", None):
                    args = dict(getattr(fc, "args", {}) or {})
                    return fc.name, args  # type: ignore[return-value]
    except Exception:
        pass
    return None


def plan_and_preview(prompt: str) -> dict[str, Any]:
    """Convert natural language into a validated tool call and return its preview."""
    cleaned = prompt.strip()
    if not cleaned:
        raise ControlServiceError("Prompt cannot be empty.")

    planned = _deterministic_plan(cleaned)
    planner_source = "deterministic"

    if planned is None:
        planned = _plan_with_gemini_function_calling(cleaned)
        planner_source = "gemini_function_calling"

    if planned is None:
        raise ControlServiceError(
            "Could not match a supported computer control tool for this command."
        )

    tool_name, arguments = planned
    preview = preview_action(tool_name, arguments)
    preview["planner_source"] = planner_source
    return preview


def handle_natural_command(
    prompt: str, *, confirmed: bool = False
) -> dict[str, Any]:
    """Full pipeline: intent -> tool -> permission -> execution -> verification."""
    cleaned = prompt.strip()
    if not cleaned:
        return {"handled_as_action": False, "status": "chat"}

    planned = _deterministic_plan(cleaned)
    planner_source = "deterministic"

    # Only invoke Gemini function-calling router if input looks action-related or has fuzzy app mention
    lower = cleaned.lower()
    if planned is None and (
        any(v in lower for v in ACTION_VERBS) or _fuzzy_match_app(lower) is not None
    ):
        planned = _plan_with_gemini_function_calling(cleaned)
        planner_source = "gemini_function_calling"

    if planned is None:
        return {"handled_as_action": False, "status": "chat"}

    tool_name, arguments = planned
    preview = preview_action(tool_name, arguments)
    preview["planner_source"] = planner_source

    if not preview["permission_ok"]:
        return {
            "handled_as_action": True,
            "status": "permission_denied",
            "verified": False,
            "preview": preview,
            "message": preview["permission_reason"]
            or "Required computer control permission is disabled.",
        }

    if preview["requires_confirmation"] and not confirmed:
        return {
            "handled_as_action": True,
            "status": "awaiting_confirmation",
            "verified": False,
            "preview": preview,
            "message": f"Confirmation required: {preview['human_summary']}",
        }

    exec_res = execute_action(preview["action_id"], confirmed=True)
    result_obj = exec_res.get("result", {})
    verified = bool(result_obj.get("verified", True))

    if tool_name == "open_app":
        display = result_obj.get("display_name", arguments.get("app_name", "Application"))
        procs = ", ".join(result_obj.get("processes", []))
        msg = f"Verified: Opened {display} (process: {procs})."
    else:
        msg = f"Verified: {preview['human_summary']}."

    return {
        "handled_as_action": True,
        "status": "executed",
        "verified": verified,
        "preview": preview,
        "result": result_obj,
        "message": msg,
    }
