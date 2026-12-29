"""Voice recognition (Faster Whisper), TTS (edge-tts), and optional OpenWakeWord service."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import edge_tts
import av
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


def _decode_audio_to_16k_mono(audio_path: str) -> np.ndarray:
    """Decode WebM/WAV/MP3 audio to 16kHz mono float32 PCM without metadata_errors."""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    chunks: list[np.ndarray] = []
    with av.open(audio_path, mode="r") as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            raise VoiceServiceError("No audio stream found in recording.")
        stream = audio_streams[0]
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                arr = resampled.to_ndarray()
                chunks.append(arr.reshape(-1).astype(np.float32))
        for resampled in resampler.resample(None):
            arr = resampled.to_ndarray()
            chunks.append(arr.reshape(-1).astype(np.float32))

    if not chunks:
        raise VoiceServiceError("Audio recording contained no decodable samples.")
    return np.concatenate(chunks)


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

        audio_array = _decode_audio_to_16k_mono(tmp_path)
        model = _get_whisper_model()
        segments, info = model.transcribe(
            audio_array,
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


def _clean_text_for_tts(text: str) -> str:
    """Strip markdown formatting so spoken responses sound natural."""
    cleaned = re.sub(r"```[\s\S]*?```", " code block ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"[*_#>~]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def select_tts_voice(text: str, language: str = "auto") -> str:
    """Pick a natural English (en-IN-PrabhatNeural) or Tamil (ta-IN-ValluvarNeural) voice."""
    if language == "ta":
        return settings.tts_voice_ta
    if language == "en":
        return settings.tts_voice_en
    if TAMIL_CHAR_RE.search(text):
        return settings.tts_voice_ta
    return settings.tts_voice_en


def _synthesize_windows_sapi_wav(text: str) -> bytes:
    """Offline fallback using Windows built-in System.Speech.Synthesis."""
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            tmp_path = tmp.name

        escaped_text = text.replace("'", "''")
        escaped_path = tmp_path.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$synth.SetOutputToWaveFile('{escaped_path}'); "
            f"$synth.Speak('{escaped_text}'); "
            "$synth.Dispose()"
        )
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            shell=False,
            capture_output=True,
            text=True,
            timeout=25,
        )
        if completed.returncode != 0:
            raise VoiceServiceError(
                f"Windows offline TTS failed: {completed.stderr.strip()}"
            )
        wav_bytes = Path(tmp_path).read_bytes()
        if len(wav_bytes) <= 44:
            raise VoiceServiceError("Windows offline TTS returned empty audio.")
        return wav_bytes
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


async def synthesize_speech(
    text: str, language: str = "auto"
) -> tuple[bytes, str, str]:
    """Synthesize speech via edge-tts with offline Windows SAPI fallback.

    Returns (audio_bytes, media_type, engine_name).
    """
    cleaned = _clean_text_for_tts(text)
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
        if audio_bytes:
            return audio_bytes, "audio/mpeg", "edge-tts"
    except Exception:
        pass

    # Fallback to offline Windows SpeechSynthesizer
    try:
        wav_bytes = _synthesize_windows_sapi_wav(cleaned)
        return wav_bytes, "audio/wav", "windows-sapi"
    except VoiceServiceError:
        raise
    except Exception as exc:
        raise VoiceServiceError(
            f"Both Edge TTS and offline Windows TTS failed ({type(exc).__name__}): {exc}"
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
