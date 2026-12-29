"""Voice interaction routes: Faster Whisper STT, edge-tts TTS, and OpenWakeWord."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.security import verify_local_request
from app.services.voice_service import (
    VoiceServiceError,
    detect_wakeword_from_wav,
    get_voice_status,
    synthesize_speech,
    transcribe_audio,
)

router = APIRouter(prefix="/api/voice", tags=["voice"])


class SpeakRequest(BaseModel):
    """Payload for text-to-speech synthesis."""

    text: str = Field(..., min_length=1, max_length=4000)
    language: Literal["auto", "en", "ta"] = Field(default="auto")


@router.get("/status", dependencies=[Depends(verify_local_request)])
def voice_status() -> dict[str, Any]:
    """Return STT, TTS, and optional OpenWakeWord status."""
    return get_voice_status()


@router.post("/transcribe", dependencies=[Depends(verify_local_request)])
async def transcribe_endpoint(
    file: UploadFile = File(...),
    language: Literal["auto", "en", "ta"] = Form("auto"),
) -> dict[str, Any]:
    """Transcribe uploaded audio in English or Tamil using Faster Whisper."""
    audio_bytes = await file.read()
    try:
        return await run_in_threadpool(
            transcribe_audio,
            audio_bytes,
            file.filename or "recording.webm",
            language,
        )
    except VoiceServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/speak", dependencies=[Depends(verify_local_request)])
async def speak_endpoint(request: SpeakRequest) -> Response:
    """Synthesize natural English or Tamil speech and return audio."""
    try:
        audio_bytes, media_type, engine_used = await synthesize_speech(
            text=request.text,
            language=request.language,
        )
        return Response(
            content=audio_bytes,
            media_type=media_type,
            headers={
                "Cache-Control": "no-store",
                "X-TTS-Engine": engine_used,
            },
        )
    except VoiceServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post("/wakeword", dependencies=[Depends(verify_local_request)])
async def wakeword_endpoint(file: UploadFile = File(...)) -> dict[str, Any]:
    """Detect 'Hey TIGER' using OpenWakeWord when custom model is available."""
    wav_bytes = await file.read()
    try:
        return await run_in_threadpool(detect_wakeword_from_wav, wav_bytes)
    except VoiceServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
