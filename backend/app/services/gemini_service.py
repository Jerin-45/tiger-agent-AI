"""Official Google Gen AI SDK service for TIGER AI."""

from __future__ import annotations

from typing import Any, Iterator

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import (
    DEFAULT_GEMINI_MODEL,
    SUPPORTED_GEMINI_MODELS,
    get_gemini_api_key,
    settings,
)

BASE_SYSTEM_INSTRUCTION = (
    "You are TIGER AI, a helpful, concise, and intelligent personal AI assistant "
    "running on the user's Windows desktop. "
    "When introducing yourself or greeting the user, introduce yourself clearly as "
    "TIGER AI, their personal AI assistant. "
    "You fluently support both English and Tamil (தமிழ்). "
    "Respond in the same language the user uses unless they ask otherwise, "
    "and support natural bilingual English/Tamil conversation."
)

LANGUAGE_HINTS = {
    "en": "Respond in clear, natural English.",
    "ta": "Respond in clear, natural Tamil (தமிழ்).",
    "auto": "Respond in English or Tamil matching the user's message language.",
}


class GeminiServiceError(Exception):
    """Sanitized error raised when Gemini API cannot fulfill a request."""


def resolve_model(requested_model: str | None) -> str:
    """Validate and resolve the Gemini model name."""
    candidate = (requested_model or "").strip() or settings.gemini_model
    if candidate not in SUPPORTED_GEMINI_MODELS:
        raise GeminiServiceError(
            f"Unsupported Gemini model '{candidate}'. "
            f"Supported models: {', '.join(SUPPORTED_GEMINI_MODELS)}."
        )
    return candidate


def get_gemini_status() -> dict[str, Any]:
    """Return Gemini integration status without exposing the API key."""
    api_key = get_gemini_api_key()
    configured = len(api_key) > 0
    return {
        "configured": configured,
        "status": "ready" if configured else "missing_api_key",
        "default_model": settings.gemini_model or DEFAULT_GEMINI_MODEL,
        "supported_models": list(SUPPORTED_GEMINI_MODELS),
        "languages": ["auto", "en", "ta"],
        "sdk": "google-genai",
    }


def _build_contents(
    history: list[dict[str, Any]], user_message: str
) -> list[types.Content]:
    """Convert stored SQLite history plus current user message into GenAI Contents."""
    contents: list[types.Content] = []
    for item in history:
        role = "model" if item.get("role") == "assistant" else "user"
        text = str(item.get("content", "")).strip()
        if text:
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=text)],
                )
            )

    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
    )
    return contents


def stream_gemini_response(
    user_message: str,
    history: list[dict[str, Any]],
    model: str | None = None,
    language: str = "auto",
    memories: list[dict[str, Any]] | None = None,
) -> Iterator[str]:
    """Stream text chunks from Google Gemini using the official google-genai SDK."""
    api_key = get_gemini_api_key()
    if not api_key:
        raise GeminiServiceError(
            "GEMINI_API_KEY is not configured in the backend environment (.env)."
        )

    selected_model = resolve_model(model)
    lang_hint = LANGUAGE_HINTS.get(language, LANGUAGE_HINTS["auto"])
    memory_block = ""
    if memories:
        formatted = "\n".join(
            f"- [{m.get('category', 'memory')}] {m.get('title', '')}: {m.get('content', '')}"
            for m in memories
        )
        memory_block = (
            "\n\nRelevant personal memory from SQLite (use to personalize your response):\n"
            f"<personal_memory>\n{formatted}\n</personal_memory>"
        )

    system_instruction = (
        f"{BASE_SYSTEM_INSTRUCTION}\n\nLanguage preference: {lang_hint}{memory_block}"
    )
    contents = _build_contents(history, user_message)

    try:
        client = genai.Client(api_key=api_key)
        response_stream = client.models.generate_content_stream(
            model=selected_model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
            ),
        )
        for chunk in response_stream:
            text = getattr(chunk, "text", None)
            if text:
                yield text
    except genai_errors.APIError as exc:
        raise GeminiServiceError(
            f"Gemini API error ({exc.code}): {exc.message}"
        ) from exc
    except Exception as exc:
        raise GeminiServiceError(
            f"Failed to communicate with Gemini API: {type(exc).__name__}"
        ) from exc
