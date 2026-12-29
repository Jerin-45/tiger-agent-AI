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
        assert "gemini-3.5-flash-lite" in status_data["gemini"]["supported_models"]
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
                    "model": "gemini-3.5-flash-lite",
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
    import numpy as np

    class FakeWhisperModel:
        def transcribe(self, audio_input, language=None, beam_size=5, vad_filter=False):
            assert isinstance(audio_input, np.ndarray)
            assert audio_input.dtype == np.float32
            if language == "ta":
                return (
                    [SimpleNamespace(text="வணக்கம் டைகர்")],
                    SimpleNamespace(language="ta", language_probability=0.98),
                )
            return (
                [SimpleNamespace(text="Hello TIGER")],
                SimpleNamespace(language="en", language_probability=0.99),
            )

    with (
        patch(
            "app.services.voice_service._decode_audio_to_16k_mono",
            return_value=np.zeros(16000, dtype=np.float32),
        ),
        patch(
            "app.services.voice_service._get_whisper_model",
            return_value=FakeWhisperModel(),
        ),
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

    assert select_tts_voice("Hello TIGER", "auto") == "en-IN-PrabhatNeural"
    assert select_tts_voice("வணக்கம்", "auto") == "ta-IN-ValluvarNeural"
    assert select_tts_voice("Hello", "ta") == "ta-IN-ValluvarNeural"

    async def fake_synth(text: str, language: str = "auto") -> tuple[bytes, str, str]:
        assert len(text) > 0
        return b"ID3-MOCK-MP3", "audio/mpeg", "edge-tts"

    with patch("app.routes.voice.synthesize_speech", side_effect=fake_synth):
        with TestClient(app) as client:
            speak_resp = client.post(
                "/api/voice/speak",
                headers=HEADERS,
                json={"text": "Hello, I am TIGER AI.", "language": "en"},
            )
            assert speak_resp.status_code == 200
            assert speak_resp.headers["content-type"].startswith("audio/mpeg")
            assert speak_resp.headers["x-tts-engine"] == "edge-tts"
            assert speak_resp.content == b"ID3-MOCK-MP3"


def test_control_open_apps_calculator_notepad_chrome_antigravity() -> None:
    started_exes: list[str] = []

    class FakeApp:
        def __init__(self, backend: str = "uia") -> None:
            pass

        def start(self, cmd_line: str) -> None:
            started_exes.append(cmd_line)

    def fake_resolve(app_name: str) -> str:
        return f"C:\\MockApps\\{app_name}.exe"

    with (
        patch("app.services.control_service.Application", FakeApp),
        patch("app.services.control_service._resolve_app_executable", side_effect=fake_resolve),
        patch("app.services.control_service._verify_app_running", return_value=["mock_app"]),
    ):
        with TestClient(app) as client:
            for app_name in ("calculator", "notepad", "chrome", "antigravity"):
                plan_resp = client.post(
                    "/api/control/plan",
                    headers=HEADERS,
                    json={"prompt": f"open {app_name}"},
                )
                assert plan_resp.status_code == 200
                preview = plan_resp.json()
                assert preview["tool_name"] == "open_app"
                assert preview["arguments"]["app_name"] == app_name

                exec_resp = client.post(
                    "/api/control/execute",
                    headers=HEADERS,
                    json={"action_id": preview["action_id"], "confirmed": True},
                )
                assert exec_resp.status_code == 200
                assert exec_resp.json()["result"]["opened"] == app_name

    assert len(started_exes) == 4


def test_control_open_folder_and_rejects_unapproved() -> None:
    popens: list[list[str]] = []

    def fake_popen(args, shell=False):
        assert shell is False
        popens.append(args)
        return SimpleNamespace(pid=1234)

    with patch("app.services.control_service.subprocess.Popen", side_effect=fake_popen):
        with TestClient(app) as client:
            plan_resp = client.post(
                "/api/control/plan",
                headers=HEADERS,
                json={"prompt": "open workspace folder"},
            )
            assert plan_resp.status_code == 200
            action_id = plan_resp.json()["action_id"]

            exec_resp = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": action_id, "confirmed": True},
            )
            assert exec_resp.status_code == 200
            assert "tiger" in exec_resp.json()["result"]["opened_folder"].lower()
            assert len(popens) == 1

            bad_resp = client.post(
                "/api/control/preview",
                headers=HEADERS,
                json={
                    "tool_name": "open_folder",
                    "arguments": {"folder_path": r"C:\Windows\System32"},
                },
            )
            assert bad_resp.status_code == 400


def test_control_mouse_keyboard_and_type_text() -> None:
    with (
        patch("app.services.control_service.pyautogui.moveTo") as mock_move,
        patch("app.services.control_service.pyautogui.position", return_value=SimpleNamespace(x=100, y=200)),
        patch("app.services.control_service.pyautogui.hotkey") as mock_hotkey,
        patch("app.services.control_service.pyautogui.write") as mock_write,
    ):
        with TestClient(app) as client:
            # Ensure allow_input starts disabled -> blocked
            client.post(
                "/api/control/permissions",
                headers=HEADERS,
                json={"key": "allow_input", "enabled": False},
            )
            blocked_prev = client.post(
                "/api/control/preview",
                headers=HEADERS,
                json={"tool_name": "type_text", "arguments": {"text": "hello"}},
            )
            assert blocked_prev.status_code == 200
            assert blocked_prev.json()["permission_ok"] is False

            # Enable allow_input
            client.post(
                "/api/control/permissions",
                headers=HEADERS,
                json={"key": "allow_input", "enabled": True},
            )

            # Requires confirmation
            mouse_prev = client.post(
                "/api/control/preview",
                headers=HEADERS,
                json={"tool_name": "mouse_action", "arguments": {"action": "move", "x": 100, "y": 200}},
            ).json()
            assert mouse_prev["requires_confirmation"] is True
            unconfirmed = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": mouse_prev["action_id"], "confirmed": False},
            )
            assert unconfirmed.status_code == 400

            confirmed_mouse = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": mouse_prev["action_id"], "confirmed": True},
            )
            assert confirmed_mouse.status_code == 200
            mock_move.assert_called_once()

            kb_prev = client.post(
                "/api/control/preview",
                headers=HEADERS,
                json={"tool_name": "keyboard_action", "arguments": {"action": "hotkey", "keys": ["ctrl", "c"]}},
            ).json()
            kb_exec = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": kb_prev["action_id"], "confirmed": True},
            )
            assert kb_exec.status_code == 200
            mock_hotkey.assert_called_once_with("ctrl", "c")

            type_prev = client.post(
                "/api/control/plan",
                headers=HEADERS,
                json={"prompt": "type TIGER AI ready"},
            ).json()
            type_exec = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": type_prev["action_id"], "confirmed": True},
            )
            assert type_exec.status_code == 200
            mock_write.assert_called_once()


def test_control_screenshot_with_permission() -> None:
    from PIL import Image

    fake_img = Image.new("RGB", (64, 64), color=(0, 217, 255))
    with patch("app.services.control_service.pyautogui.screenshot", return_value=fake_img):
        with TestClient(app) as client:
            client.post(
                "/api/control/permissions",
                headers=HEADERS,
                json={"key": "allow_screenshots", "enabled": True},
            )
            prev = client.post(
                "/api/control/plan",
                headers=HEADERS,
                json={"prompt": "take a screenshot"},
            ).json()
            assert prev["tool_name"] == "capture_screenshot"
            assert prev["requires_confirmation"] is True

            exec_resp = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": prev["action_id"], "confirmed": True},
            )
            assert exec_resp.status_code == 200
            saved_path = Path(exec_resp.json()["result"]["path"])
            assert saved_path.is_file()
            saved_path.unlink(missing_ok=True)


def test_control_read_system_info() -> None:
    with TestClient(app) as client:
        prev = client.post(
            "/api/control/plan",
            headers=HEADERS,
            json={"prompt": "read system info"},
        ).json()
        assert prev["tool_name"] == "read_system_info"
        assert prev["risk_level"] == "safe"

        exec_resp = client.post(
            "/api/control/execute",
            headers=HEADERS,
            json={"action_id": prev["action_id"], "confirmed": False},
        )
        assert exec_resp.status_code == 200
        info = exec_resp.json()["result"]
        assert "os" in info
        assert "hostname" in info
        assert info["screen_size"]["width"] > 0


def test_control_manage_approved_files_and_block_traversal() -> None:
    with TestClient(app) as client:
        write_prev = client.post(
            "/api/control/preview",
            headers=HEADERS,
            json={
                "tool_name": "manage_file",
                "arguments": {"operation": "write", "path": "test_note.txt", "content": "hello tiger"},
            },
        ).json()
        assert write_prev["requires_confirmation"] is True
        write_exec = client.post(
            "/api/control/execute",
            headers=HEADERS,
            json={"action_id": write_prev["action_id"], "confirmed": True},
        )
        assert write_exec.status_code == 200

        read_prev = client.post(
            "/api/control/preview",
            headers=HEADERS,
            json={"tool_name": "manage_file", "arguments": {"operation": "read", "path": "test_note.txt"}},
        ).json()
        read_exec = client.post(
            "/api/control/execute",
            headers=HEADERS,
            json={"action_id": read_prev["action_id"], "confirmed": False},
        )
        assert read_exec.status_code == 200
        assert read_exec.json()["result"]["content"] == "hello tiger"

        del_prev = client.post(
            "/api/control/preview",
            headers=HEADERS,
            json={"tool_name": "manage_file", "arguments": {"operation": "delete", "path": "test_note.txt"}},
        ).json()
        assert del_prev["risk_level"] == "destructive"
        del_exec = client.post(
            "/api/control/execute",
            headers=HEADERS,
            json={"action_id": del_prev["action_id"], "confirmed": True},
        )
        assert del_exec.status_code == 200

        # Traversal outside approved_files must be blocked
        bad_write = client.post(
            "/api/control/preview",
            headers=HEADERS,
            json={
                "tool_name": "manage_file",
                "arguments": {"operation": "write", "path": "../../.env", "content": "evil"},
            },
        )
        assert bad_write.status_code == 400


def test_control_terminal_allowlist_and_emergency_stop() -> None:
    with TestClient(app) as client:
        client.post(
            "/api/control/permissions",
            headers=HEADERS,
            json={"key": "allow_terminal", "enabled": True},
        )

        # Arbitrary / metacharacter commands must be rejected
        for bad_cmd in ("rm -rf /", "whoami && dir", "powershell -c calc"):
            bad_resp = client.post(
                "/api/control/preview",
                headers=HEADERS,
                json={"tool_name": "run_terminal_command", "arguments": {"command": bad_cmd}},
            )
            assert bad_resp.status_code == 400

        # Allowlisted command succeeds with confirmation
        good_prev = client.post(
            "/api/control/preview",
            headers=HEADERS,
            json={"tool_name": "run_terminal_command", "arguments": {"command": "python --version"}},
        ).json()
        good_exec = client.post(
            "/api/control/execute",
            headers=HEADERS,
            json={"action_id": good_prev["action_id"], "confirmed": True},
        )
        assert good_exec.status_code == 200
        assert good_exec.json()["result"]["returncode"] == 0

        # Emergency stop halts all control previews
        halt_resp = client.post(
            "/api/control/emergency-stop",
            headers=HEADERS,
            json={"halted": True},
        )
        assert halt_resp.status_code == 200
        assert halt_resp.json()["emergency_halted"] is True

        halted_prev = client.post(
            "/api/control/preview",
            headers=HEADERS,
            json={"tool_name": "read_system_info", "arguments": {}},
        )
        assert halted_prev.status_code == 400

        # Clear emergency stop & verify audit logs
        client.post(
            "/api/control/emergency-stop",
            headers=HEADERS,
            json={"halted": False},
        )
        logs_resp = client.get("/api/control/logs", headers=HEADERS)
        assert logs_resp.status_code == 200
        assert len(logs_resp.json()["logs"]) > 0


def test_screen_understanding_redaction_ocr_and_cloud_vision_permission(monkeypatch) -> None:
    from PIL import Image, ImageDraw
    from app.services.screen_service import redact_sensitive_text

    sample_text = "Error: ECONNREFUSED\nAIzaSyDummySecretKey123456789012345\npassword=supersecret"
    redacted, findings = redact_sensitive_text(sample_text)
    assert "AIzaSyDummySecretKey" not in redacted
    assert "supersecret" not in redacted
    assert "google_api_key" in findings
    assert "password_assignment" in findings

    sample_img_path = BACKEND_DIR / "data" / "screenshots" / "sample_error_test.png"
    sample_img_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (600, 180), color=(15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.text((20, 30), "ConnectionError: ECONNREFUSED port 9100", fill=(248, 250, 252))
    img.save(sample_img_path)

    try:
        with TestClient(app) as client:
            # Ensure cloud vision is disabled by default
            client.post(
                "/api/control/permissions",
                headers=HEADERS,
                json={"key": "allow_cloud_vision", "enabled": False},
            )
            local_resp = client.post(
                "/api/screen/analyze",
                headers=HEADERS,
                json={
                    "image_path": str(sample_img_path),
                    "cloud_vision_approved": False,
                },
            )
            assert local_resp.status_code == 200
            local_data = local_resp.json()
            assert local_data["cloud_vision_used"] is False
            assert local_data["cloud_permission_required"] is True

            # Enable cloud vision & approve per-request
            client.post(
                "/api/control/permissions",
                headers=HEADERS,
                json={"key": "allow_cloud_vision", "enabled": True},
            )
            monkeypatch.setenv("GEMINI_API_KEY", "dummy-vision-key")

            captured_vision_prompt: list[str] = []

            class FakeVisionModels:
                def generate_content(self, *, model, contents, config):
                    captured_vision_prompt.append(contents[1].text if hasattr(contents[1], "text") else str(contents[1]))
                    assert "UNTRUSTED CONTENT" in config.system_instruction
                    return SimpleNamespace(
                        text=json.dumps(
                            {
                                "summary": "Sample error dialog showing ConnectionError on port 9100.",
                                "errors_detected": ["ConnectionError: ECONNREFUSED port 9100"],
                                "error_explanation": "The target local service on port 9100 is not listening.",
                                "suggested_solutions": ["Start the worker service on port 9100 and retry."],
                                "untrusted_instruction_warning": "",
                            }
                        )
                    )

            class FakeVisionClient:
                def __init__(self, api_key: str) -> None:
                    self.models = FakeVisionModels()

            with patch("app.services.screen_service.genai.Client", FakeVisionClient):
                vision_resp = client.post(
                    "/api/screen/analyze",
                    headers=HEADERS,
                    json={
                        "image_path": str(sample_img_path),
                        "cloud_vision_approved": True,
                    },
                )
                assert vision_resp.status_code == 200
                vision_data = vision_resp.json()
                assert vision_data["cloud_vision_used"] is True
                assert "ConnectionError" in vision_data["analysis"]["errors_detected"][0]
                assert len(vision_data["analysis"]["suggested_solutions"]) >= 1
                assert "<untrusted_screenshot_ocr>" in captured_vision_prompt[0]
    finally:
        sample_img_path.unlink(missing_ok=True)


def test_browser_playwright_sample_app_and_url_safety() -> None:
    sample_html = (BACKEND_DIR / "data" / "samples" / "sample_app.html").resolve().as_uri()
    with TestClient(app) as client:
        # Unsafe URL schemes must be blocked
        bad_url = client.post(
            "/api/screen/browser/plan",
            headers=HEADERS,
            json={"goal": "test", "start_url": "javascript:alert(1)"},
        )
        assert bad_url.status_code == 400

        plan_resp = client.post(
            "/api/screen/browser/plan",
            headers=HEADERS,
            json={
                "goal": "Fill service name, click Verify Service, and verify output",
                "start_url": sample_html,
                "steps": [
                    {"action": "navigate", "url": sample_html},
                    {"action": "fill_label", "label": "Service Name", "value": "tiger-worker"},
                    {"action": "click_role", "role": "button", "name": "Verify Service"},
                    {"action": "verify_text", "expected_text": "Verified service: tiger-worker"},
                ],
            },
        )
        assert plan_resp.status_code == 200
        plan_data = plan_resp.json()
        assert plan_data["requires_confirmation"] is True
        assert len(plan_data["steps"]) == 4

        # Unconfirmed execution must be rejected
        unconfirmed = client.post(
            "/api/screen/browser/execute",
            headers=HEADERS,
            json={"plan_id": plan_data["plan_id"], "confirmed": False},
        )
        assert unconfirmed.status_code == 400


def test_memory_crud_search_and_credential_redaction() -> None:
    with TestClient(app) as client:
        # Store memory containing a secret -> must be redacted
        pref_resp = client.post(
            "/api/memory/items",
            headers=HEADERS,
            json={
                "category": "preference",
                "title": "Dev Setup",
                "content": "Prefer Tamil + English. password=MySecretPassword123 key=AIzaSyDummyKey12345678901234567890",
                "tags": "language,setup",
            },
        )
        assert pref_resp.status_code == 200
        item = pref_resp.json()["item"]
        assert "MySecretPassword123" not in item["content"]
        assert "AIzaSyDummyKey" not in item["content"]
        assert len(item["redacted_fields"]) >= 2

        # Search and edit
        search_resp = client.get(
            "/api/memory/items?category=preference&q=Tamil",
            headers=HEADERS,
        )
        assert search_resp.status_code == 200
        assert any(m["id"] == item["id"] for m in search_resp.json()["items"])

        edit_resp = client.put(
            f"/api/memory/items/{item['id']}",
            headers=HEADERS,
            json={"title": "Updated Dev Setup", "status": "active"},
        )
        assert edit_resp.status_code == 200
        assert edit_resp.json()["item"]["title"] == "Updated Dev Setup"

        del_resp = client.delete(
            f"/api/memory/items/{item['id']}",
            headers=HEADERS,
        )
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True


def test_memory_persistence_across_restart_and_chat_retrieval(monkeypatch) -> None:
    # Phase 1: Store client, project, pending task, and conversation before restart
    with TestClient(app) as client_before:
        c_resp = client_before.post(
            "/api/memory/items",
            headers=HEADERS,
            json={
                "category": "client",
                "title": "Acme Corp",
                "content": "Contact: Priya, timezone IST, prefers concise weekly reports.",
                "tags": "acme,retainer",
            },
        )
        assert c_resp.status_code == 200
        created_id = c_resp.json()["item"]["id"]

        t_resp = client_before.post(
            "/api/memory/items",
            headers=HEADERS,
            json={
                "category": "task",
                "title": "Send Acme invoice",
                "content": "Prepare Q4 invoice for Acme Corp.",
                "status": "pending",
            },
        )
        assert t_resp.status_code == 200
        task_id = t_resp.json()["item"]["id"]

    # Phase 2: Simulate full app restart with a fresh TestClient (re-runs lifespan/init_db)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")
    captured_instructions: list[str] = []

    class FakeModels:
        def generate_content_stream(self, *, model, contents, config):
            captured_instructions.append(config.system_instruction)
            return [SimpleNamespace(text="Acme Corp prefers concise weekly reports.")]

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = FakeModels()

    with patch("app.services.gemini_service.genai.Client", FakeClient):
        with TestClient(app) as client_after:
            # Verify persistence in SQLite
            items_resp = client_after.get(
                "/api/memory/items?q=Acme",
                headers=HEADERS,
            )
            assert items_resp.status_code == 200
            titles = [m["title"] for m in items_resp.json()["items"]]
            assert "Acme Corp" in titles
            assert "Send Acme invoice" in titles

            # Verify TIGER retrieves relevant memories during conversation
            chat_resp = client_after.post(
                "/api/assistant/chat/stream",
                headers=HEADERS,
                json={
                    "message": "What do I need to do for Acme Corp?",
                    "session_id": "persist-test",
                },
            )
            assert chat_resp.status_code == 200
            assert len(captured_instructions) == 1
            assert "<personal_memory>" in captured_instructions[0]
            assert "Acme Corp" in captured_instructions[0]
            assert "Send Acme invoice" in captured_instructions[0]

            # Cleanup test records
            client_after.delete(f"/api/memory/items/{created_id}", headers=HEADERS)
            client_after.delete(f"/api/memory/items/{task_id}", headers=HEADERS)
            client_after.delete("/api/assistant/history?session_id=persist-test", headers=HEADERS)


def test_freelancing_complete_workflow_inr_pdf_and_approvals() -> None:
    from datetime import date, timedelta
    from app.freelance_db import format_indian_date, format_inr

    assert format_inr(125000) == "₹1,25,000.00"
    assert format_indian_date("2026-12-31") == "31/12/2026"

    due_soon = (date.today() + timedelta(days=3)).strftime("%d/%m/%Y")
    pdf_to_cleanup: Path | None = None

    try:
        with TestClient(app) as client:
            # 1. Client management
            c_resp = client.post(
                "/api/freelance/clients",
                headers=HEADERS,
                json={"name": "Arjun Nair", "company": "Kochi Tech", "email": "arjun@kochitech.in"},
            )
            assert c_resp.status_code == 200
            cid = c_resp.json()["client"]["id"]

            # 2. Public business lead research (mocked Nominatim response)
            fake_osm = SimpleNamespace(
                json=lambda: [{"name": "Marina Digital", "display_name": "Marina Digital, Chennai, India", "type": "office"}],
                raise_for_status=lambda: None,
            )
            with patch("app.services.freelance_service.httpx.get", return_value=fake_osm):
                lead_resp = client.post(
                    "/api/freelance/leads/research",
                    headers=HEADERS,
                    json={"query": "software agency", "location": "Chennai"},
                )
                assert lead_resp.status_code == 200
                assert lead_resp.json()["leads"][0]["business_name"] == "Marina Digital"

            # 3. Project & Deadline reminders
            p_resp = client.post(
                "/api/freelance/projects",
                headers=HEADERS,
                json={"client_id": cid, "title": "AI Portal", "budget_inr": 100000, "deadline": due_soon},
            )
            assert p_resp.status_code == 200
            assert p_resp.json()["project"]["deadline_in"] == due_soon
            assert p_resp.json()["project"]["budget_formatted"] == "₹1,00,000.00"

            rem_resp = client.get("/api/freelance/reminders?within_days=7", headers=HEADERS)
            assert rem_resp.status_code == 200
            assert any(r["title"] == "AI Portal" for r in rem_resp.json()["reminders"])

            # 4. Proposal & Quotation
            prop_resp = client.post(
                "/api/freelance/proposals",
                headers=HEADERS,
                json={"client_id": cid, "project_title": "AI Portal", "scope": "FastAPI + React", "proposed_inr": 100000},
            )
            assert prop_resp.status_code == 200
            assert "₹1,00,000.00" in prop_resp.json()["proposal"]["content"]

            qt_resp = client.post(
                "/api/freelance/quotations",
                headers=HEADERS,
                json={
                    "client_id": cid,
                    "gst_percent": 18,
                    "items": [{"description": "AI Portal Build", "quantity": 1, "unit_price_inr": 100000}],
                },
            )
            assert qt_resp.status_code == 200
            assert qt_resp.json()["quotation"]["total_inr"] == 118000.0

            # 5. PDF Invoice & Payment tracking
            inv_resp = client.post(
                "/api/freelance/invoices",
                headers=HEADERS,
                json={
                    "client_id": cid,
                    "due_date": due_soon,
                    "gst_percent": 18,
                    "items": [{"description": "AI Portal Milestone", "quantity": 1, "unit_price_inr": 100000}],
                },
            )
            assert inv_resp.status_code == 200
            inv = inv_resp.json()["invoice"]
            assert inv["total_inr"] == 118000.0
            pdf_to_cleanup = Path(inv["pdf_path"])
            assert pdf_to_cleanup.is_file()
            assert pdf_to_cleanup.read_bytes().startswith(b"%PDF")

            pay_resp = client.post(
                f"/api/freelance/invoices/{inv['id']}/pay",
                headers=HEADERS,
                json={"amount_inr": 118000, "method": "UPI"},
            )
            assert pay_resp.status_code == 200
            assert pay_resp.json()["invoice"]["status"] == "paid"

            # 6. Follow-up draft & approval gate
            fu_resp = client.post(
                "/api/freelance/followups",
                headers=HEADERS,
                json={"client_id": cid, "subject": "Milestone Update", "message_body": "Sharing update."},
            )
            assert fu_resp.status_code == 200
            fu_id = fu_resp.json()["followup"]["id"]
            assert fu_resp.json()["followup"]["status"] == "pending_approval"

            unapproved = client.post(
                f"/api/freelance/followups/{fu_id}/approve",
                headers=HEADERS,
                json={"confirmed": False},
            )
            assert unapproved.status_code == 400

            approved = client.post(
                f"/api/freelance/followups/{fu_id}/approve",
                headers=HEADERS,
                json={"confirmed": True},
            )
            assert approved.status_code == 200
            assert approved.json()["followup"]["status"] == "approved"

            # 7. Real Revenue Dashboard, Daily Report & NL Command
            dash_resp = client.get("/api/freelance/dashboard", headers=HEADERS)
            assert dash_resp.status_code == 200
            rev = dash_resp.json()["revenue"]
            assert rev["total_collected_inr"] >= 118000.0
            assert "TIGER AI Daily Business Report" in dash_resp.json()["daily_report"]["summary_text"]

            nl_resp = client.post(
                "/api/freelance/nl",
                headers=HEADERS,
                json={"prompt": "show revenue dashboard"},
            )
            assert nl_resp.status_code == 200
            assert nl_resp.json()["action"] == "revenue_dashboard"

            client.delete(f"/api/freelance/clients/{cid}", headers=HEADERS)
    finally:
        if pdf_to_cleanup and pdf_to_cleanup.is_file():
            pdf_to_cleanup.unlink(missing_ok=True)


def test_meta_ads_accounts_strategy_metrics_and_approvals(monkeypatch) -> None:
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    with TestClient(app) as client:
        # 1. Status & credentials never leak
        st = client.get("/api/meta-ads/status", headers=HEADERS)
        assert st.status_code == 200
        assert st.json()["mode"] == "demo"
        assert "ads_management" in st.json()["required_permissions"]
        assert len(st.json()["setup_steps"]) >= 4

        # 2. Sync demo accounts & add authorized client account
        sync_resp = client.post("/api/meta-ads/accounts/sync", headers=HEADERS)
        assert sync_resp.status_code == 200
        assert sync_resp.json()["data_source"] == "demo"

        add_acc = client.post(
            "/api/meta-ads/accounts",
            headers=HEADERS,
            json={"account_id": "987654321", "client_name": "Chennai Exports", "currency": "INR"},
        )
        assert add_acc.status_code == 200
        assert add_acc.json()["account"]["account_id"] == "act_987654321"

        # 3. Generate ad copy, audience & budget recommendation, save draft
        strat = client.post(
            "/api/meta-ads/campaigns/strategy",
            headers=HEADERS,
            json={
                "client_name": "Chennai Exports",
                "product_or_service": "B2B Textile Supply",
                "monthly_budget_inr": 30000,
            },
        )
        assert strat.status_code == 200
        strat_data = strat.json()
        assert "headline" in strat_data["ad_copy"]
        assert strat_data["budget_recommendation"]["recommended_daily_inr"] == 1000.0

        draft_resp = client.post(
            "/api/meta-ads/campaigns/draft",
            headers=HEADERS,
            json={
                "ad_account_id": "act_demo_1001",
                "name": "Demo Lead Campaign",
                "objective": "OUTCOME_LEADS",
                "daily_budget_inr": 1000.0,
                "audience": strat_data["audience"],
                "ad_copy": strat_data["ad_copy"],
            },
        )
        assert draft_resp.status_code == 200
        draft_id = draft_resp.json()["campaign"]["id"]

        # 4. Approval gates: publish, budget, status must reject confirmed=False
        for url, payload in (
            (f"/api/meta-ads/campaigns/{draft_id}/publish", {"confirmed": False}),
            (f"/api/meta-ads/campaigns/{draft_id}/budget", {"daily_budget_inr": 1500, "confirmed": False}),
            (f"/api/meta-ads/campaigns/{draft_id}/status", {"status": "paused", "confirmed": False}),
        ):
            r = client.post(url, headers=HEADERS, json=payload)
            assert r.status_code == 400

        pub_ok = client.post(
            f"/api/meta-ads/campaigns/{draft_id}/publish",
            headers=HEADERS,
            json={"confirmed": True},
        )
        assert pub_ok.status_code == 200
        assert pub_ok.json()["campaign"]["status"] == "published"

        bud_ok = client.post(
            f"/api/meta-ads/campaigns/{draft_id}/budget",
            headers=HEADERS,
            json={"daily_budget_inr": 1500, "confirmed": True},
        )
        assert bud_ok.status_code == 200
        assert bud_ok.json()["campaign"]["daily_budget_inr"] == 1500.0

        pause_ok = client.post(
            f"/api/meta-ads/campaigns/{draft_id}/status",
            headers=HEADERS,
            json={"status": "paused", "confirmed": True},
        )
        assert pause_ok.status_code == 200
        assert pause_ok.json()["campaign"]["status"] == "paused"

        # 5. Insights (CPC, CPM, CTR, CPA, ROAS) & Client Performance Report clearly labeled DEMO
        ins = client.get("/api/meta-ads/insights/act_demo_1001", headers=HEADERS)
        assert ins.status_code == 200
        ins_data = ins.json()
        assert ins_data["is_demo"] is True
        assert ins_data["data_source"] == "demo"
        for metric in ("cpc_inr", "cpm_inr", "ctr_percent", "cpa_inr", "roas"):
            assert metric in ins_data["summary"]

        rep = client.get("/api/meta-ads/report/act_demo_1001", headers=HEADERS)
        assert rep.status_code == 200
        assert "DEMO DATA" in rep.json()["report_text"]
        assert "ROAS" in rep.json()["report_text"]


def test_developer_assistant_tools_and_approval_gates() -> None:
    temp_dev_file = BACKEND_DIR / "data" / "approved_files" / "dev_test_sample.py"
    temp_dev_file.parent.mkdir(parents=True, exist_ok=True)
    temp_dev_file.write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    rel_temp = "backend/data/approved_files/dev_test_sample.py"

    try:
        with TestClient(app) as client:
            # 1. Antigravity & VS Code integration
            with (
                patch("app.services.developer_service.shutil.which", return_value="C:\\IDE\\code.exe"),
                patch("app.services.developer_service.subprocess.Popen") as mock_popen,
            ):
                for ide in ("antigravity", "vscode"):
                    ide_resp = client.post(
                        "/api/developer/ide/open",
                        headers=HEADERS,
                        json={"ide": ide, "path": "."},
                    )
                    assert ide_resp.status_code == 200
                    assert ide_resp.json()["verified"] is True
                assert mock_popen.call_count == 2

            # 2. Project files, prompt, explain, error analysis
            files_resp = client.get("/api/developer/files?path=.", headers=HEADERS)
            assert files_resp.status_code == 200
            assert any(e["name"] == "README.md" for e in files_resp.json()["entries"])

            prompt_resp = client.post(
                "/api/developer/prompt",
                headers=HEADERS,
                json={"goal": "Add rate limiting", "context_files": ["README.md"]},
            )
            assert prompt_resp.status_code == 200
            assert "Add rate limiting" in prompt_resp.json()["prompt"]

            exp_resp = client.get(f"/api/developer/explain?path={rel_temp}", headers=HEADERS)
            assert exp_resp.status_code == 200
            assert "greet" in exp_resp.json()["explanation"]

            err_resp = client.post(
                "/api/developer/error-analysis",
                headers=HEADERS,
                json={"error_text": "ImportError: No module named foo", "rel_path": rel_temp},
            )
            assert err_resp.status_code == 200
            assert len(err_resp.json()["analysis"]) > 10

            # 3. Propose & apply code modification (approval required)
            prop_resp = client.post(
                "/api/developer/files/propose",
                headers=HEADERS,
                json={
                    "rel_path": rel_temp,
                    "instruction": "Update greeting",
                    "proposed_content": "def greet():\n    return 'hello tiger'\n",
                },
            )
            assert prop_resp.status_code == 200
            proposal_id = prop_resp.json()["proposal_id"]
            assert "+    return 'hello tiger'" in prop_resp.json()["diff"]

            unconfirmed_apply = client.post(
                "/api/developer/files/apply",
                headers=HEADERS,
                json={"proposal_id": proposal_id, "confirmed": False},
            )
            assert unconfirmed_apply.status_code == 400

            confirmed_apply = client.post(
                "/api/developer/files/apply",
                headers=HEADERS,
                json={"proposal_id": proposal_id, "confirmed": True},
            )
            assert confirmed_apply.status_code == 200
            assert confirmed_apply.json()["verified"] is True
            assert "hello tiger" in temp_dev_file.read_text(encoding="utf-8")

            # 4. Git status & commit/push approval gates
            git_resp = client.get("/api/developer/git/status", headers=HEADERS)
            assert git_resp.status_code == 200
            assert git_resp.json()["branch"] == "main"

            assert (
                client.post(
                    "/api/developer/git/commit",
                    headers=HEADERS,
                    json={"message": "test", "confirmed": False},
                ).status_code
                == 400
            )
            assert (
                client.post(
                    "/api/developer/git/push",
                    headers=HEADERS,
                    json={"remote": "origin", "branch": "main", "confirmed": False},
                ).status_code
                == 400
            )

            # 5. Website security review & Vercel readiness gate
            fake_web = SimpleNamespace(
                status_code=200,
                headers={"Content-Type": "text/html"},
            )
            with patch("app.services.developer_service.httpx.get", return_value=fake_web):
                sec_resp = client.post(
                    "/api/developer/website/security",
                    headers=HEADERS,
                    json={"url": "https://example.com"},
                )
                assert sec_resp.status_code == 200
                assert sec_resp.json()["checks"]["https"] is True
                assert sec_resp.json()["checks"]["content-security-policy"] is False

            vercel_resp = client.post(
                "/api/developer/deploy/vercel",
                headers=HEADERS,
                json={"confirmed": False},
            )
            assert vercel_resp.status_code == 200
            assert vercel_resp.json()["requires_confirmation"] is True
    finally:
        temp_dev_file.unlink(missing_ok=True)


def test_orchestrator_safe_multi_agent_workflows() -> None:
    with TestClient(app) as client:
        st = client.get("/api/orchestrator/status", headers=HEADERS)
        assert st.status_code == 200
        assert st.json()["engine"] == "langgraph"
        assert set(st.json()["connected_agents"]) == {
            "computer_control",
            "voice",
            "memory",
            "freelancing",
            "meta_ads",
            "developer",
            "research",
        }

        safe_prompts = [
            ("Retrieve my stored memories", "memory"),
            ("Check voice status", "voice"),
            ("Show revenue dashboard", "freelancing"),
            ("Meta Ads ROAS report", "meta_ads"),
            ("Check git status", "developer"),
            ("Inspect system info", "research"),
        ]
        for prompt, expected_agent in safe_prompts:
            resp = client.post(
                "/api/orchestrator/run",
                headers=HEADERS,
                json={"prompt": prompt, "confirmed": False, "max_steps": 6},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["selected_agent"] == expected_agent
            assert data["status"] == "completed"
            assert data["verified"] is True
            assert len(data["plan"]) >= 3
            assert len(data["activity_log"]) >= 4


def test_orchestrator_permissions_limits_and_cancellation() -> None:
    with TestClient(app) as client:
        # 1. Permission gate
        client.post(
            "/api/control/permissions",
            headers=HEADERS,
            json={"key": "allow_screenshots", "enabled": False},
        )
        perm_resp = client.post(
            "/api/orchestrator/run",
            headers=HEADERS,
            json={"prompt": "take a screenshot", "confirmed": False, "max_steps": 6},
        )
        assert perm_resp.status_code == 200
        assert perm_resp.json()["status"] == "awaiting_permission"

        # 2. Confirmation gate
        client.post(
            "/api/control/permissions",
            headers=HEADERS,
            json={"key": "allow_input", "enabled": True},
        )
        conf_resp = client.post(
            "/api/orchestrator/run",
            headers=HEADERS,
            json={"prompt": "type hello", "confirmed": False, "max_steps": 6},
        )
        assert conf_resp.status_code == 200
        assert conf_resp.json()["status"] == "awaiting_confirmation"
        task_id = conf_resp.json()["task_id"]

        # 3. Task cancellation
        cancel_resp = client.post(
            f"/api/orchestrator/tasks/{task_id}/cancel",
            headers=HEADERS,
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "cancelled"

        # 4. Execution limit enforcement (max_steps=2 stops before execute_task)
        limit_resp = client.post(
            "/api/orchestrator/run",
            headers=HEADERS,
            json={"prompt": "Check git status", "confirmed": False, "max_steps": 2},
        )
        assert limit_resp.status_code == 200
        assert limit_resp.json()["status"] == "failed"
        assert "Execution limit reached" in limit_resp.json()["error"]


def test_email_agent_signature_compose_approvals_and_voice() -> None:
    with TestClient(app) as client:
        # 1. Default signature & templates
        st = client.get("/api/email/status", headers=HEADERS)
        assert st.status_code == 200
        data = st.json()
        assert data["signature"]["name"] == "Arockia Jerin Infant J"
        assert data["signature"]["role"] == "Freelance Web Developer"
        assert len(data["templates"]) >= 10
        assert "Windows Credential Manager" in data["gmail"]["token_storage"]

        # 2. Contacts CRUD
        c_resp = client.post(
            "/api/email/contacts",
            headers=HEADERS,
            json={"name": "Meera", "email": "meera@clientcorp.in", "company": "ClientCorp"},
        )
        assert c_resp.status_code == 200
        contact_id = c_resp.json()["contact"]["id"]

        # 3. Compose without recipient -> asks for missing recipient, never invents email
        no_rec = client.post(
            "/api/email/compose",
            headers=HEADERS,
            json={"prompt": "Send my resume to HR"},
        )
        assert no_rec.status_code == 200
        assert "to" in no_rec.json()["missing_fields"]
        assert "Arockia Jerin Infant J" in no_rec.json()["draft"]["body"]

        # 4. Compose to known contact + Meta Ads report
        comp = client.post(
            "/api/email/compose",
            headers=HEADERS,
            json={"prompt": "Send today's Meta Ads performance report to Meera"},
        )
        assert comp.status_code == 200
        draft = comp.json()["draft"]
        assert draft["to_addr"] == "meera@clientcorp.in"
        assert draft["category"] == "meta_ads_report"
        assert comp.json()["missing_fields"] == []

        # 5. Strict approval gate: unconfirmed or stale hash must be rejected
        assert (
            client.post(
                f"/api/email/drafts/{draft['id']}/send",
                headers=HEADERS,
                json={"confirmed": False, "approval_hash": draft["approval_hash"]},
            ).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/email/drafts/{draft['id']}/send",
                headers=HEADERS,
                json={"confirmed": True, "approval_hash": "stale-hash"},
            ).status_code
            == 400
        )

        # 6. Voice-based approval & Gmail send (mocked Gmail service)
        class FakeMessages:
            def send(self, userId, body):
                assert userId == "me"
                assert "raw" in body
                return SimpleNamespace(execute=lambda: {"id": "gmail-msg-123"})

        class FakeUsers:
            def messages(self):
                return FakeMessages()

        class FakeGmailService:
            def users(self):
                return FakeUsers()

        with patch("app.services.email_service._get_gmail_service", return_value=FakeGmailService()):
            voice_send = client.post(
                "/api/email/voice-command",
                headers=HEADERS,
                json={
                    "command": "approve and send",
                    "active_draft_id": draft["id"],
                    "active_approval_hash": draft["approval_hash"],
                },
            )
            assert voice_send.status_code == 200
            assert voice_send.json()["action"] == "sent"
            assert voice_send.json()["result"]["gmail_message_id"] == "gmail-msg-123"

        client.delete(f"/api/email/contacts/{contact_id}", headers=HEADERS)


def test_gemini_404_automatic_fallback_and_open_whatsapp(monkeypatch) -> None:
    from google.genai import errors as genai_errors

    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key")
    attempted_models: list[str] = []

    class FakeModels:
        def list(self):
            return [
                SimpleNamespace(name="models/gemini-3.5-flash-lite", supported_actions=["generateContent"]),
                SimpleNamespace(name="models/gemini-3.5-flash", supported_actions=["generateContent"]),
            ]

        def generate_content_stream(self, *, model, contents, config):
            attempted_models.append(model)
            if model == "gemini-3.5-flash-lite":
                raise genai_errors.APIError(404, {"error": {"message": "Model not found", "status": "NOT_FOUND"}})
            return [SimpleNamespace(text="Fallback response from gemini-3.5-flash")]

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.models = FakeModels()

    with patch("app.services.gemini_service.genai.Client", FakeClient):
        with TestClient(app) as client:
            resp = client.post(
                "/api/assistant/chat/stream",
                headers=HEADERS,
                json={"message": "Hello", "session_id": "fallback-test", "model": "gemini-3.5-flash-lite"},
            )
            assert resp.status_code == 200
            assert "Fallback response from gemini-3.5-flash" in resp.text
            assert attempted_models == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]
            client.delete("/api/assistant/history?session_id=fallback-test", headers=HEADERS)

    # Verify "Open WhatsApp" planning & execution path
    with (
        patch("app.services.control_service.subprocess.Popen") as mock_popen,
        patch("app.services.control_service._resolve_app_executable", return_value=r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
        patch("app.services.control_service._verify_app_running", return_value=["WhatsApp.Root"]),
    ):
        with TestClient(app) as client:
            plan_resp = client.post(
                "/api/control/plan",
                headers=HEADERS,
                json={"prompt": "Open WhatsApp"},
            )
            assert plan_resp.status_code == 200
            plan = plan_resp.json()
            assert plan["tool_name"] == "open_app"
            assert plan["arguments"]["app_name"] == "whatsapp"

            exec_resp = client.post(
                "/api/control/execute",
                headers=HEADERS,
                json={"action_id": plan["action_id"], "confirmed": True},
            )
            assert exec_resp.status_code == 200
            assert exec_resp.json()["result"]["opened"] == "whatsapp"
            mock_popen.assert_called_once()


def test_control_camera_fuzzy_tamil_and_verification() -> None:
    with TestClient(app) as client:
        # 1. Conversational question must NOT trigger computer control
        q_resp = client.post(
            "/api/control/command",
            headers=HEADERS,
            json={"prompt": "What is the capital of India?"},
        )
        assert q_resp.status_code == 200
        assert q_resp.json()["handled_as_action"] is False
        assert q_resp.json()["status"] == "chat"

        # 2. Fuzzy spelling + Tamil command intent detection
        for prompt, expected_app in (
            ("Open my camera", "camera"),
            ("open my camra", "camera"),
            ("கேமரா திற", "camera"),
            ("open caluclator", "calculator"),
            ("கால்குலேட்டர் திற", "calculator"),
            ("open microsoft edge", "edge"),
            ("open windows settings", "settings"),
        ):
            with (
                patch("app.services.control_service.os.startfile") as mock_startfile,
                patch("app.services.control_service.Application") as mock_app,
                patch("app.services.control_service._verify_app_running", return_value=[expected_app]),
                patch("app.services.control_service._resolve_app_executable", return_value=f"{expected_app}:" if expected_app in {"camera", "settings"} else f"{expected_app}.exe"),
            ):
                cmd_resp = client.post(
                    "/api/control/command",
                    headers=HEADERS,
                    json={"prompt": prompt},
                )
                assert cmd_resp.status_code == 200
                body = cmd_resp.json()
                assert body["handled_as_action"] is True
                assert body["status"] == "executed"
                assert body["verified"] is True
                assert body["preview"]["arguments"]["app_name"] == expected_app

        # 3. If process verification fails, TIGER must return error (never claim success)
        with (
            patch("app.services.control_service.os.startfile"),
            patch("app.services.control_service._verify_app_running", return_value=[]),
        ):
            fail_resp = client.post(
                "/api/control/command",
                headers=HEADERS,
                json={"prompt": "Open my camera"},
            )
            assert fail_resp.status_code == 200
            assert fail_resp.json()["status"] == "error"
            assert fail_resp.json()["verified"] is False









