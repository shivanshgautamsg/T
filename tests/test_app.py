"""Tests for FastAPI endpoints and WebSocket round-trip."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.brain import Brain
from core.config import DEFAULT_CONFIG
from core.memory import MemoryStore
import main as main_mod


def _make_test_app(tmp_path: Path, monkeypatch):
    cfg = {
        **DEFAULT_CONFIG,
        "memory": {"db_path": str(tmp_path / "app.db"), "working_history_limit": 10},
    }
    mem = MemoryStore(tmp_path / "app.db")
    brain = Brain(cfg=cfg, memory=mem)
    monkeypatch.setattr(brain, "ask", lambda text: f"Echo from T: {text}")

    async def fake_tts(text: str, cfg=None) -> str:
        return "ZmFrZS1tcDM="

    monkeypatch.setattr(main_mod, "synthesize_speech_b64", fake_tts)
    app = main_mod.create_app(cfg=cfg, memory=mem, brain=brain)
    return app, mem


def test_http_endpoints_and_websocket(tmp_path: Path, monkeypatch) -> None:
    app, mem = _make_test_app(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            r_root = client.get("/")
            assert r_root.status_code == 200
            assert "T // SMART HUB" in r_root.text

            r_health = client.get("/api/health")
            assert r_health.status_code == 200
            assert r_health.json()["assistant"] == "T"
            assert r_health.json()["voice"] == "en-IN-NeerjaNeural"

            r_status = client.get("/api/status")
            assert r_status.status_code == 200
            assert r_status.json()["devices"]["tab"] == "online"

            r_chat = client.post("/api/chat", json={"text": "hello T"})
            assert r_chat.status_code == 200
            assert r_chat.json()["reply"] == "Echo from T: hello T"
            assert r_chat.json()["audio"] == "ZmFrZS1tcDM="

            r_mem = client.get("/api/memories")
            assert r_mem.status_code == 200
            assert "facts" in r_mem.json()

            r_tasks = client.get("/api/tasks")
            assert r_tasks.status_code == 200
            assert r_tasks.json()["tasks"] == []

            with client.websocket_connect("/ws") as ws:
                ws.send_json({"text": "play Starboy"})
                msg1 = ws.receive_json()
                assert msg1 == {"state": "thinking", "transcript": "play Starboy"}
                msg2 = ws.receive_json()
                assert msg2["state"] == "speaking"
                assert msg2["reply"] == "Echo from T: play Starboy"
                assert msg2["audio"] == "ZmFrZS1tcDM="
    finally:
        mem.close()
