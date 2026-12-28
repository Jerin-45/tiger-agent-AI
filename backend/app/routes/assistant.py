"""Assistant status and Gemini streaming chat routes."""

from __future__ import annotations

import json
from typing import Any, Iterator, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_gemini_api_key, settings
from app.database import (
    add_chat_message,
    check_db_health,
    clear_chat_history,
    get_chat_history,
    retrieve_relevant_memories,
)
from app.security import verify_local_request
from app.services.gemini_service import (
    GeminiServiceError,
    get_gemini_status,
    resolve_model,
    stream_gemini_response,
)

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class ChatRequest(BaseModel):
    """Payload for streaming AI chat requests."""

    message: str = Field(..., min_length=1, max_length=8000)
    session_id: str = Field(default="default", min_length=1, max_length=64)
    model: str | None = Field(default=None)
    language: Literal["auto", "en", "ta"] = Field(default="auto")


@router.get("/status", dependencies=[Depends(verify_local_request)])
def assistant_status() -> dict[str, Any]:
    """Return TIGER AI assistant readiness and Gemini API connection status."""
    db_info = check_db_health()
    return {
        "name": db_info["app_name"],
        "version": settings.version,
        "state": "ready",
        "database": db_info["status"],
        "gemini": get_gemini_status(),
    }


@router.get("/history", dependencies=[Depends(verify_local_request)])
def read_history(
    session_id: str = Query(default="default", min_length=1, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Return persisted conversation history from SQLite."""
    messages = get_chat_history(session_id=session_id, limit=limit)
    return {"session_id": session_id, "messages": messages}


@router.delete("/history", dependencies=[Depends(verify_local_request)])
def delete_history(
    session_id: str = Query(default="default", min_length=1, max_length=64),
) -> dict[str, Any]:
    """Clear persisted conversation history for a session."""
    deleted = clear_chat_history(session_id=session_id)
    return {"session_id": session_id, "deleted": deleted}


def _sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/chat/stream", dependencies=[Depends(verify_local_request)])
def chat_stream(request: ChatRequest) -> StreamingResponse:
    """Stream a Gemini response over SSE and persist conversation history."""
    cleaned_message = request.message.strip()
    if not cleaned_message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message cannot be empty.",
        )

    if not get_gemini_api_key():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured in the backend environment (.env).",
        )

    try:
        selected_model = resolve_model(request.model)
    except GeminiServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    prior_history = get_chat_history(session_id=request.session_id, limit=30)
    relevant_memories = retrieve_relevant_memories(cleaned_message, limit=8)
    add_chat_message(
        session_id=request.session_id,
        role="user",
        content=cleaned_message,
        model=selected_model,
        language=request.language,
    )

    def event_generator() -> Iterator[str]:
        chunks: list[str] = []
        try:
            for chunk_text in stream_gemini_response(
                user_message=cleaned_message,
                history=prior_history,
                model=selected_model,
                language=request.language,
                memories=relevant_memories,
            ):
                chunks.append(chunk_text)
                yield _sse_event({"type": "chunk", "text": chunk_text})

            full_response = "".join(chunks).strip()
            saved = add_chat_message(
                session_id=request.session_id,
                role="assistant",
                content=full_response or "(empty response)",
                model=selected_model,
                language=request.language,
            )
            yield _sse_event(
                {
                    "type": "done",
                    "model": selected_model,
                    "message_id": saved.get("id"),
                }
            )
        except GeminiServiceError as exc:
            yield _sse_event({"type": "error", "detail": str(exc)})
        except Exception as exc:
            yield _sse_event(
                {"type": "error", "detail": f"Streaming failed: {type(exc).__name__}"}
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
