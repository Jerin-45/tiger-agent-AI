"""Convert natural language requests into validated structured tool calls."""

from __future__ import annotations

import json
import re
from typing import Any

from google import genai
from google.genai import types

from app.config import get_gemini_api_key, settings
from app.services.control_service import (
    ALLOWLISTED_TERMINAL_COMMANDS,
    ControlServiceError,
    ToolName,
    preview_action,
)

PLANNER_SYSTEM_PROMPT = """You are the TIGER AI Computer Control Planner.
Convert the user's natural-language request into ONE structured JSON tool call.
You MUST respond with valid JSON ONLY matching:
{"tool_name": "<tool>", "arguments": { ... }}

Allowed tools and arguments:
1. open_app: {"app_name": "calculator" | "notepad" | "chrome" | "antigravity" | "explorer" | "paint"}
2. open_folder: {"folder_path": "workspace" | "desktop" | "documents" | "downloads" | "<approved_path>"}
3. mouse_action: {"action": "move" | "click" | "double_click" | "right_click" | "scroll", "x": int?, "y": int?, "clicks": int?}
4. keyboard_action: {"action": "press" | "hotkey", "keys": ["ctrl", "c"]}
5. type_text: {"text": "<text to type>"}
6. capture_screenshot: {"filename": "<optional name>"}
7. read_system_info: {}
8. manage_file: {"operation": "list" | "read" | "write" | "delete", "path": "<relative path>", "content": "<optional>"}
9. run_terminal_command: {"command": one of """ + json.dumps(list(ALLOWLISTED_TERMINAL_COMMANDS.keys())) + """}

Never invent arbitrary shell commands. Pick the closest safe structured tool."""


def _deterministic_plan(prompt: str) -> tuple[ToolName, dict[str, Any]] | None:
    lower = prompt.strip().lower()

    for app_name in ("calculator", "notepad", "chrome", "antigravity", "explorer", "paint"):
        if re.search(rf"\b(open|launch|start)\s+{app_name}\b", lower) or lower == app_name:
            return "open_app", {"app_name": app_name}

    if "screenshot" in lower or "screen shot" in lower:
        return "capture_screenshot", {}

    if "system info" in lower or "system information" in lower or "screen size" in lower:
        return "read_system_info", {}

    for alias in ("workspace", "tiger", "desktop", "documents", "downloads", "approved_files", "screenshots"):
        if alias in lower and ("open" in lower or "folder" in lower or "directory" in lower):
            return "open_folder", {"folder_path": alias}

    type_match = re.match(r"^(?:type|write\s+text)\s+(.+)$", prompt.strip(), re.IGNORECASE)
    if type_match:
        return "type_text", {"text": type_match.group(1).strip()}

    if "list" in lower and "file" in lower:
        return "manage_file", {"operation": "list", "path": "."}

    for cmd in ALLOWLISTED_TERMINAL_COMMANDS:
        if cmd in lower:
            return "run_terminal_command", {"command": cmd}

    return None


def plan_and_preview(prompt: str) -> dict[str, Any]:
    """Convert natural language into a validated tool call and return its preview."""
    cleaned = prompt.strip()
    if not cleaned:
        raise ControlServiceError("Prompt cannot be empty.")

    planned = _deterministic_plan(cleaned)
    planner_source = "deterministic"

    if planned is None:
        api_key = get_gemini_api_key()
        if not api_key:
            raise ControlServiceError(
                "Could not match a built-in command and GEMINI_API_KEY is not set "
                "for natural-language tool planning."
            )
        try:
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=cleaned,
                config=types.GenerateContentConfig(
                    system_instruction=PLANNER_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                ),
            )
            parsed = json.loads(resp.text or "{}")
            tool_name = parsed.get("tool_name")
            arguments = parsed.get("arguments", {})
            if not isinstance(tool_name, str) or not isinstance(arguments, dict):
                raise ControlServiceError("Planner returned invalid tool call structure.")
            planned = (tool_name, arguments)  # type: ignore[assignment]
            planner_source = "gemini"
        except ControlServiceError:
            raise
        except Exception as exc:
            raise ControlServiceError(
                f"Failed to plan action from natural language ({type(exc).__name__})."
            ) from exc

    tool_name, arguments = planned
    preview = preview_action(tool_name, arguments)
    preview["planner_source"] = planner_source
    return preview
