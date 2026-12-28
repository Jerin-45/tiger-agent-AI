"""Voice recognition (Faster Whisper), TTS (edge-tts), and optional OpenWakeWord service."""

from __future__ import annotations

import importlib.util
import os
import re
import tempfile
import wave
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from faster_whisper import WhisperModel

from app.config import settings

TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")

_whisper_model_instance: WhisperModel | None = None
_wakeword_model_instance: Any = None

WAKEWORD_TRAINING_STEPS = [
    "Install openwakeword and an ONNX/TFLite runtime in a compatible Python environment (e.g. Python 3.11/3.12 with onnxruntime).",
    "Generate positive synthetic audio clips for the phrase 'Hey TIGER' using OpenWakeWord's automated_model_training notebook (Piper TTS + room impulse augmentation).",
    "Collect or use OpenWakeWord's negative/background speech datasets (e.g., ACAV100M / AudioSet) to minimize false activations.",
    "Train the lightweight classifier to export 'hey_tiger.onnx'.",
    "Place the exported model at backend/models/hey_tiger.onnx (or set TIGER_WAKEWORD_MODEL in .env) and restart TIGER AI.",
]


class VoiceServiceError(Exception):
    """Raised when STT, TTS, or wake-word processing fails."""


def _get_whisper_model() -> WhisperModel:
    global _whisper_model_instance
    if _whisper_model_instance is None:
        _whisper_model_instance = WhisperModel(
            settings.whisper_model,
            device="cpu",
            compute_type="int8",
        )
    return _whisper_model_instance


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    language: str = "auto",
) -> dict[str, Any]:
    """Transcribe English or Tamil speech using Faster Whisper."""
    if not audio_bytes:
        raise VoiceServiceError("Audio payload is empty.")

    suffix = Path(filename).suffix or ".webm"
    lang_arg = None if language == "auto" else language

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        model = _get_whisper_model()
        segments, info = model.transcribe(
            tmp_path,
            language=lang_arg,
            beam_size=5,
            vad_filter=False,
        )
        text = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
        return {
            "text": text,
            "language": getattr(info, "language", language),
            "language_probability": round(
                float(getattr(info, "language_probability", 0.0)), 3
            ),
            "model": settings.whisper_model,
        }
    except VoiceServiceError:
        raise
    except Exception as exc:
        raise VoiceServiceError(
            f"Speech recognition failed ({type(exc).__name__}): {exc}"
        ) from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def select_tts_voice(text: str, language: str = "auto") -> str:
    """Pick a natural English or Tamil neural voice."""
    if language == "ta":
        return settings.tts_voice_ta
    if language == "en":
        return settings.tts_voice_en
    if TAMIL_CHAR_RE.search(text):
        return settings.tts_voice_ta
    return settings.tts_voice_en


async def synthesize_speech(text: str, language: str = "auto") -> bytes:
    """Synthesize natural speech audio (MP3 bytes) using edge-tts."""
    cleaned = text.strip()
    if not cleaned:
        raise VoiceServiceError("Cannot synthesize empty text.")

    voice = select_tts_voice(cleaned, language)
    try:
        communicate = edge_tts.Communicate(cleaned, voice)
        audio_chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                data = chunk.get("data")
                if isinstance(data, (bytes, bytearray)):
                    audio_chunks.append(bytes(data))
        audio_bytes = b"".join(audio_chunks)
        if not audio_bytes:
            raise VoiceServiceError("TTS engine returned no audio data.")
        return audio_bytes
    except VoiceServiceError:
        raise
    except Exception as exc:
        raise VoiceServiceError(
            f"Text-to-speech failed ({type(exc).__name__}): {exc}"
        ) from exc


def get_wakeword_status() -> dict[str, Any]:
    """Check whether OpenWakeWord and the custom 'Hey TIGER' model are available."""
    openwakeword_installed = importlib.util.find_spec("openwakeword") is not None
    model_exists = settings.wakeword_model_path.is_file()
    available = openwakeword_installed and model_exists

    if not openwakeword_installed and not model_exists:
        reason = (
            "OpenWakeWord package is not installed in this Python 3.15 environment "
            "and custom model 'hey_tiger.onnx' was not found. Push-to-talk remains active."
        )
    elif not openwakeword_installed:
        reason = "OpenWakeWord package is not installed. Push-to-talk remains active."
    elif not model_exists:
        reason = (
            f"Custom wake-word model not found at {settings.wakeword_model_path}. "
            "Push-to-talk remains active."
        )
    else:
        reason = "Custom 'Hey TIGER' wake-word model loaded and ready."

    return {
        "available": available,
        "wakeword": "Hey TIGER",
        "openwakeword_installed": openwakeword_installed,
        "model_exists": model_exists,
        "model_path": str(settings.wakeword_model_path),
        "fallback_mode": "push-to-talk",
        "reason": reason,
        "training_steps": WAKEWORD_TRAINING_STEPS,
    }


def detect_wakeword_from_wav(wav_bytes: bytes) -> dict[str, Any]:
    """Run OpenWakeWord inference on 16kHz mono PCM WAV bytes when available."""
    status_info = get_wakeword_status()
    if not status_info["available"]:
        raise VoiceServiceError(status_info["reason"])

    global _wakeword_model_instance
    if _wakeword_model_instance is None:
        from openwakeword.model import Model  # type: ignore[import-not-found]

        _wakeword_model_instance = Model(
            wakeword_models=[str(settings.wakeword_model_path)]
        )

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            tmp.write(wav_bytes)
            tmp_path = tmp.name

        with wave.open(tmp_path, "rb") as wf:
            frames = wf.readframes(wf.getnframes())
        audio_int16 = np.frombuffer(frames, dtype=np.int16)
        prediction = _wakeword_model_instance.predict(audio_int16)
        max_score = max((float(v) for v in prediction.values()), default=0.0)
        return {
            "wakeword": "Hey TIGER",
            "detected": max_score >= 0.5,
            "score": round(max_score, 4),
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def get_voice_status() -> dict[str, Any]:
    """Return full voice subsystem status (STT, TTS, WakeWord)."""
    return {
        "stt": {
            "engine": "faster-whisper",
            "model": settings.whisper_model,
            "languages": ["auto", "en", "ta"],
            "ready": True,
        },
        "tts": {
            "engine": "edge-tts",
            "voice_en": settings.tts_voice_en,
            "voice_ta": settings.tts_voice_ta,
            "ready": True,
        },
        "wakeword": get_wakeword_status(),
    }
