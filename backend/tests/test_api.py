"""Tests for TIGER AI local FastAPI backend and Gemini integration."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["TIGER_API_TOKEN"] = "test-local-token"
os.environ["TIGER_DB_PATH"] = str(BACKEND_DIR / "data" / "test_tiger_ai.db")

from app.main import app  # noqa: E402

HEADERS = {"X-API-Token": "test-local-token"}


def test_health_requires_token() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 401

        bad_response = client.get(
            "/api/health", headers={"X-API-Token": "wrong-token"}
        )
        assert bad_response.status_code == 401


def test_health_and_assistant_status_never_leak_api_key(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gemini-key-should-not-leak")
    with TestClient(app) as client:
        health_resp = client.get("/api/health", headers=HEADERS)
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert health_data["status"] == "ok"
        assert health_data["app"] == "TIGER AI"
        assert health_data["database"] == "connected"
        assert health_data["gemini_configured"] is True
        assert "secret-gemini-key" not in health_resp.text

        status_resp = client.get("/api/assistant/status", headers=HEADERS)
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["gemini"]["configured"] is True
        assert status_data["gemini"]["sdk"] == "google-genai"
        assert "gemini-2.5-flash" in status_data["gemini"]["supported_models"]
        assert "secret-gemini-key" not in status_resp.text


def test_chat_stream_requires_api_key_and_valid_model(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(app) as client:
        resp = client.post(
            "/api/assistant/chat/stream",
            headers=HEADERS,
            json={"message": "Hello"},
        )
        assert resp.status_code == 503
        assert "GEMINI_API_KEY" in resp.json()["detail"]

    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")
    with TestClient(app) as client:
        bad_model = client.post(
            "/api/assistant/chat/stream",
            headers=HEADERS,
            json={"message": "Hello", "model": "unsupported-model"},
        )
        assert bad_model.status_code == 400


def test_streaming_chat_history_and_tamil_support(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")
    captured_calls: list[dict] = []

    class FakeModels:
        def generate_content_stream(self, *, model, contents, config):
            captured_calls.append(
                {
                    "model": model,
                    "contents": contents,
                    "system_instruction": config.system_instruction,
                }
            )
            return [
                SimpleNamespace(text="வணக்கம்! "),
                SimpleNamespace(text="I am TIGER AI, your personal AI assistant."),
            ]

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            assert api_key == "dummy-key"
            self.models = FakeModels()

    with patch("app.services.gemini_service.genai.Client", FakeClient):
        with TestClient(app) as client:
            client.delete("/api/assistant/history?session_id=test-session", headers=HEADERS)

            stream_resp = client.post(
                "/api/assistant/chat/stream",
                headers=HEADERS,
                json={
                    "message": "Introduce yourself",
                    "session_id": "test-session",
                    "model": "gemini-2.5-flash",
                    "language": "ta",
                },
            )
            assert stream_resp.status_code == 200
            events = []
            for line in stream_resp.text.splitlines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))

            chunk_texts = [e["text"] for e in events if e["type"] == "chunk"]
            assert "".join(chunk_texts) == (
                "வணக்கம்! I am TIGER AI, your personal AI assistant."
            )
            assert events[-1]["type"] == "done"

            assert len(captured_calls) == 1
            assert "TIGER AI" in captured_calls[0]["system_instruction"]
            assert "Tamil" in captured_calls[0]["system_instruction"]

            hist_resp = client.get(
                "/api/assistant/history?session_id=test-session",
                headers=HEADERS,
            )
            assert hist_resp.status_code == 200
            messages = hist_resp.json()["messages"]
            assert len(messages) == 2
            assert messages[0]["role"] == "user"
            assert messages[0]["content"] == "Introduce yourself"
            assert messages[1]["role"] == "assistant"
            assert "TIGER AI" in messages[1]["content"]

            del_resp = client.delete(
                "/api/assistant/history?session_id=test-session",
                headers=HEADERS,
            )
            assert del_resp.status_code == 200
            assert del_resp.json()["deleted"] == 2


def test_voice_status_and_wakeword_fallback() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/voice/status", headers=HEADERS)
        assert resp.status_code == 200
        data = resp.json()
        assert data["stt"]["engine"] == "faster-whisper"
        assert data["tts"]["engine"] == "edge-tts"
        assert data["wakeword"]["wakeword"] == "Hey TIGER"
        assert data["wakeword"]["fallback_mode"] == "push-to-talk"
        assert len(data["wakeword"]["training_steps"]) >= 3

        ww_resp = client.post(
            "/api/voice/wakeword",
            headers=HEADERS,
            files={"file": ("test.wav", b"RIFF0000WAVE", "audio/wav")},
        )
        assert ww_resp.status_code == 503
        assert "Push-to-talk" in ww_resp.json()["detail"]


def test_voice_transcribe_english_and_tamil() -> None:
    class FakeWhisperModel:
        def transcribe(self, path, language=None, beam_size=5, vad_filter=False):
            assert os.path.exists(path)
            if language == "ta":
                return (
                    [SimpleNamespace(text="வணக்கம் டைகர்")],
                    SimpleNamespace(language="ta", language_probability=0.98),
                )
            return (
                [SimpleNamespace(text="Hello TIGER")],
                SimpleNamespace(language="en", language_probability=0.99),
            )

    with patch(
        "app.services.voice_service._get_whisper_model",
        return_value=FakeWhisperModel(),
    ):
        with TestClient(app) as client:
            en_resp = client.post(
                "/api/voice/transcribe",
                headers=HEADERS,
                files={"file": ("en.webm", b"fake-audio-bytes", "audio/webm")},
                data={"language": "en"},
            )
            assert en_resp.status_code == 200
            assert en_resp.json()["text"] == "Hello TIGER"
            assert en_resp.json()["language"] == "en"

            ta_resp = client.post(
                "/api/voice/transcribe",
                headers=HEADERS,
                files={"file": ("ta.webm", b"fake-audio-bytes", "audio/webm")},
                data={"language": "ta"},
            )
            assert ta_resp.status_code == 200
            assert ta_resp.json()["text"] == "வணக்கம் டைகர்"
            assert ta_resp.json()["language"] == "ta"


def test_voice_speak_selects_english_and_tamil_voices() -> None:
    from app.services.voice_service import select_tts_voice

    assert select_tts_voice("Hello TIGER", "auto") == "en-US-AriaNeural"
    assert select_tts_voice("வணக்கம்", "auto") == "ta-IN-PallaviNeural"
    assert select_tts_voice("Hello", "ta") == "ta-IN-PallaviNeural"

    async def fake_synth(text: str, language: str = "auto") -> bytes:
        assert len(text) > 0
        return b"ID3-MOCK-MP3"

    with patch("app.routes.voice.synthesize_speech", side_effect=fake_synth):
        with TestClient(app) as client:
            speak_resp = client.post(
                "/api/voice/speak",
                headers=HEADERS,
                json={"text": "Hello, I am TIGER AI.", "language": "en"},
            )
            assert speak_resp.status_code == 200
            assert speak_resp.headers["content-type"].startswith("audio/mpeg")
            assert speak_resp.content == b"ID3-MOCK-MP3"

