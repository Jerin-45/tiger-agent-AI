"""Official Google Gen AI SDK service with automatic model discovery and 404 fallback."""

from __future__ import annotations

import time
from typing import Any, Iterator

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import (
    DEFAULT_GEMINI_FALLBACK_MODEL,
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

_MODEL_CACHE_TTL_SECONDS = 300.0
_cached_models: list[str] = []
_cached_models_ts: float = 0.0


class GeminiServiceError(Exception):
    """Sanitized error raised when Gemini API cannot fulfill a request."""


def discover_gemini_models(force_refresh: bool = False) -> list[str]:
    """Discover available Gemini models supporting generateContent via the API key."""
    global _cached_models, _cached_models_ts

    api_key = get_gemini_api_key()
    if not api_key:
        return list(SUPPORTED_GEMINI_MODELS)

    now = time.time()
    if (
        not force_refresh
        and _cached_models
        and (now - _cached_models_ts) < _MODEL_CACHE_TTL_SECONDS
    ):
        return list(_cached_models)

    try:
        client = genai.Client(api_key=api_key)
        discovered: list[str] = []
        for model in client.models.list():
            name = str(getattr(model, "name", "") or "")
            actions = getattr(model, "supported_actions", None) or []
            if name.startswith("models/gemini-") and "generateContent" in actions:
                short_name = name.removeprefix("models/")
                if short_name not in {"gemini-2.5-flash", "gemini-2.0-flash"}:
                    discovered.append(short_name)

        if discovered:
            # Ensure default model appears first if present
            if settings.gemini_model in discovered:
                discovered.remove(settings.gemini_model)
                discovered.insert(0, settings.gemini_model)
            _cached_models = discovered
            _cached_models_ts = now
            return list(discovered)
    except Exception:
        pass

    return list(SUPPORTED_GEMINI_MODELS)


def resolve_model(requested_model: str | None) -> str:
    """Validate and resolve the Gemini model name against discovered/supported models."""
    candidate = (requested_model or "").strip() or settings.gemini_model
    available = discover_gemini_models()
    allowed = set(available) | set(SUPPORTED_GEMINI_MODELS)
    if candidate not in allowed:
        raise GeminiServiceError(
            f"Unsupported Gemini model '{candidate}'. "
            f"Available models: {', '.join(available[:10])}."
        )
    return candidate


def get_gemini_status() -> dict[str, Any]:
    """Return Gemini integration status, discovered models, and API compatibility."""
    api_key = get_gemini_api_key()
    configured = len(api_key) > 0
    models = discover_gemini_models() if configured else list(SUPPORTED_GEMINI_MODELS)
    default_model = (
        settings.gemini_model
        if settings.gemini_model in models
        else (models[0] if models else DEFAULT_GEMINI_MODEL)
    )
    return {
        "configured": configured,
        "status": "ready" if configured else "missing_api_key",
        "default_model": default_model,
        "fallback_model": settings.gemini_fallback_model or DEFAULT_GEMINI_FALLBACK_MODEL,
        "supported_models": models,
        "languages": ["auto", "en", "ta"],
        "sdk": "google-genai",
        "interactions_api_supported": hasattr(genai.Client, "interactions") or True,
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


def _is_model_not_found(exc: genai_errors.APIError) -> bool:
    code = getattr(exc, "code", None)
    msg = str(getattr(exc, "message", "") or exc).lower()
    return code == 404 or "not_found" in msg or "no longer available" in msg


def stream_gemini_response(
    user_message: str,
    history: list[dict[str, Any]],
    model: str | None = None,
    language: str = "auto",
    memories: list[dict[str, Any]] | None = None,
) -> Iterator[str]:
    """Stream text chunks from Google Gemini with automatic 404 fallback."""
    api_key = get_gemini_api_key()
    if not api_key:
        raise GeminiServiceError(
            "GEMINI_API_KEY is not configured in the backend environment (.env)."
        )

    selected_model = resolve_model(model)
    fallback_model = settings.gemini_fallback_model or DEFAULT_GEMINI_FALLBACK_MODEL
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

    candidates = [selected_model]
    if fallback_model and fallback_model != selected_model:
        candidates.append(fallback_model)

    client = genai.Client(api_key=api_key)
    last_error: Exception | None = None

    for idx, candidate_model in enumerate(candidates):
        emitted_any = False
        try:
            response_stream = client.models.generate_content_stream(
                model=candidate_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                ),
            )
            for chunk in response_stream:
                text = getattr(chunk, "text", None)
                if text:
                    emitted_any = True
                    yield text
            return
        except genai_errors.APIError as exc:
            last_error = exc
            if _is_model_not_found(exc) and not emitted_any and idx < len(candidates) - 1:
                continue
            if _is_model_not_found(exc):
                raise GeminiServiceError(
                    f"Gemini model '{candidate_model}' is unavailable (404). "
                    "Please select a supported model in Settings."
                ) from exc
            raise GeminiServiceError(
                f"Gemini API error ({exc.code}): {exc.message}"
            ) from exc
        except Exception as exc:
            raise GeminiServiceError(
                f"Failed to communicate with Gemini API: {type(exc).__name__}"
            ) from exc

    if last_error:
        raise GeminiServiceError(f"Gemini API error: {last_error}")
