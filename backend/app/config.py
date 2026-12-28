"""Application configuration for TIGER AI backend."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(PROJECT_ROOT / ".env")

ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

SUPPORTED_GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

SUPPORTED_WHISPER_MODELS = ["tiny", "base", "small", "medium", "large-v3"]
DEFAULT_WHISPER_MODEL = "small"


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    app_name: str
    version: str
    host: str
    port: int
    api_token: str
    db_path: Path
    gemini_model: str
    whisper_model: str
    tts_voice_en: str
    tts_voice_ta: str
    wakeword_model_path: Path


def load_settings() -> Settings:
    """Load and validate local-only backend settings."""
    raw_host = os.getenv("TIGER_HOST", "127.0.0.1").strip()
    host = raw_host if raw_host in ALLOWED_LOCAL_HOSTS else "127.0.0.1"

    port = int(os.getenv("TIGER_PORT", "8765"))
    api_token = os.getenv("TIGER_API_TOKEN", "").strip()
    if not api_token:
        api_token = secrets.token_urlsafe(32)

    raw_db_path = os.getenv("TIGER_DB_PATH", "data/tiger_ai.db").strip()
    db_path = Path(raw_db_path)
    if not db_path.is_absolute():
        db_path = BACKEND_DIR / db_path

    raw_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    gemini_model = (
        raw_model if raw_model in SUPPORTED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL
    )

    raw_whisper = os.getenv("WHISPER_MODEL", DEFAULT_WHISPER_MODEL).strip()
    whisper_model = (
        raw_whisper
        if raw_whisper in SUPPORTED_WHISPER_MODELS
        else DEFAULT_WHISPER_MODEL
    )

    tts_voice_en = (
        os.getenv("TIGER_TTS_VOICE_EN", "en-US-AriaNeural").strip()
        or "en-US-AriaNeural"
    )
    tts_voice_ta = (
        os.getenv("TIGER_TTS_VOICE_TA", "ta-IN-PallaviNeural").strip()
        or "ta-IN-PallaviNeural"
    )

    raw_wakeword = os.getenv("TIGER_WAKEWORD_MODEL", "models/hey_tiger.onnx").strip()
    wakeword_model_path = Path(raw_wakeword)
    if not wakeword_model_path.is_absolute():
        wakeword_model_path = BACKEND_DIR / wakeword_model_path

    return Settings(
        app_name="TIGER AI",
        version="0.1.0",
        host=host,
        port=port,
        api_token=api_token,
        db_path=db_path,
        gemini_model=gemini_model,
        whisper_model=whisper_model,
        tts_voice_en=tts_voice_en,
        tts_voice_ta=tts_voice_ta,
        wakeword_model_path=wakeword_model_path,
    )


def get_gemini_api_key() -> str:
    """Read Gemini API key strictly from environment variables."""
    return os.getenv("GEMINI_API_KEY", "").strip()


settings = load_settings()
