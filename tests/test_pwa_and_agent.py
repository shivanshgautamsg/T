"""Tests for Zero-Termux PWA assets and token-protected laptop HTTP agent."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

import laptop_agent
import main as main_mod

ROOT = Path(__file__).resolve().parent.parent
PWA_DIR = ROOT / "pwa"


def test_pwa_assets_and_manifest() -> None:
    required = [
        "index.html",
        "manifest.json",
        "sw.js",
        "style.css",
        "orb.js",
        "tools.js",
        "brain.js",
        "app.js",
        "icon.svg",
    ]
    for name in required:
        assert (PWA_DIR / name).exists(), f"Missing PWA asset: {name}"

    manifest = json.loads((PWA_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone"
    assert manifest["short_name"] == "T"
    assert manifest["icons"]


def test_main_app_mounts_pwa() -> None:
    with TestClient(main_mod.app) as client:
        res = client.get("/pwa/")
        assert res.status_code == 200
        assert "T // SMART HUB" in res.text


def test_laptop_agent_auth_and_tasks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LAPTOP_AGENT_TOKEN", "my-secret-token")

    sample_file = tmp_path / "hello.txt"
    sample_file.write_text("hello from laptop", encoding="utf-8")

    seen = []

    def fake_run(cmd, capture_output, text, timeout, check):
        seen.append(cmd)
        return SimpleNamespace(returncode=0, stdout="mock-ok", stderr="")

    monkeypatch.setattr(laptop_agent.subprocess, "run", fake_run)

    with TestClient(laptop_agent.app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["device"] == "laptop"

        # Missing / wrong Bearer token must be rejected
        assert client.post("/task", json={"task_type": "shell", "target": "echo hi"}).status_code == 401
        assert (
            client.post(
                "/task",
                json={"task_type": "shell", "target": "echo hi"},
                headers={"Authorization": "Bearer wrong"},
            ).status_code
            == 401
        )

        headers = {"Authorization": "Bearer my-secret-token"}

        r_shell = client.post("/task", json={"task_type": "shell", "target": "echo hi"}, headers=headers)
        assert r_shell.status_code == 200
        assert r_shell.json()["output"] == "mock-ok"

        r_open = client.post("/task", json={"task_type": "open", "target": "code"}, headers=headers)
        assert r_open.status_code == 200
        assert any("Start-Process" in part or part == "code" for part in seen[-1])

        r_email = client.post(
            "/task",
            json={"task_type": "email", "target": "test@example.com", "extra": "Hi|Body"},
            headers=headers,
        )
        assert r_email.status_code == 200
        assert "test@example.com" in r_email.json()["output"]

        r_read = client.post(
            "/task",
            json={"task_type": "read_file", "target": str(sample_file)},
            headers=headers,
        )
        assert r_read.status_code == 200
        assert r_read.json()["output"] == "hello from laptop"
