"""Tests for offline-resilient phone, laptop, and tablet bridges."""
from __future__ import annotations

from types import SimpleNamespace

from core import config as cfg_mod
from skills import laptop_bridge, phone_bridge, tab_local


def _cfg(phone_ip: str = "100.x.y.1", laptop_ip: str = "100.x.y.2", laptop_user: str = "shivansh"):
    return {
        "devices": {
            "phone_tailscale_ip": phone_ip,
            "phone_tasker_port": 1821,
            "phone_auth_token": "secret-tok",
            "laptop_tailscale_ip": laptop_ip,
            "laptop_user": laptop_user,
            "laptop_os": "windows",
            "laptop_ssh_port": 22,
        }
    }


def test_unconfigured_devices_fail_gracefully(monkeypatch) -> None:
    monkeypatch.setattr(phone_bridge, "load_config", lambda: _cfg())
    monkeypatch.setattr(laptop_bridge, "load_config", lambda: _cfg())

    assert "not configured" in phone_bridge.make_phone_call("Mom").lower()
    assert "not configured" in laptop_bridge.run_laptop_task("shell", "dir").lower()


def test_offline_devices_fail_gracefully(monkeypatch) -> None:
    monkeypatch.setattr(phone_bridge, "load_config", lambda: _cfg(phone_ip="100.64.0.10"))
    monkeypatch.setattr(phone_bridge, "is_phone_reachable", lambda timeout=2.0: False)
    assert "offline" in phone_bridge.send_phone_message("Rohan", "whatsapp", "Hey").lower()

    monkeypatch.setattr(laptop_bridge, "load_config", lambda: _cfg(laptop_ip="100.64.0.20"))
    monkeypatch.setattr(laptop_bridge, "is_laptop_awake", lambda timeout=2.0: False)
    assert "asleep or offline" in laptop_bridge.run_laptop_task("shell", "hostname").lower()


def test_online_phone_dispatch(monkeypatch) -> None:
    monkeypatch.setattr(phone_bridge, "load_config", lambda: _cfg(phone_ip="100.64.0.10"))
    monkeypatch.setattr(phone_bridge, "is_phone_reachable", lambda timeout=2.0: True)

    captured = {}

    def fake_post(url, json, headers, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return SimpleNamespace(status_code=200, text="Done")

    monkeypatch.setattr(phone_bridge.requests, "post", fake_post)

    res1 = phone_bridge.make_phone_call("Ananya")
    assert res1 == "Done"
    assert captured["json"] == {"action": "call", "recipient": "Ananya"}
    assert captured["headers"]["Authorization"] == "Bearer secret-tok"

    res2 = phone_bridge.send_phone_message("@alex", "instagram", "On my way")
    assert res2 == "Done"
    assert captured["json"] == {
        "action": "message",
        "platform": "instagram",
        "recipient": "@alex",
        "message": "On my way",
    }


def test_online_laptop_dispatch(monkeypatch) -> None:
    monkeypatch.setattr(laptop_bridge, "load_config", lambda: _cfg(laptop_ip="100.64.0.20"))
    monkeypatch.setattr(laptop_bridge, "is_laptop_awake", lambda timeout=2.0: True)

    seen_cmds = []

    def fake_run(cmd, capture_output, text, timeout, check):
        seen_cmds.append(cmd)
        return SimpleNamespace(returncode=0, stdout="ok-output", stderr="")

    monkeypatch.setattr(laptop_bridge.subprocess, "run", fake_run)

    out_shell = laptop_bridge.run_laptop_task("shell", "echo hi")
    assert out_shell == "ok-output"
    assert "BatchMode=yes" in seen_cmds[-1]
    assert seen_cmds[-1][-1] == "echo hi"

    laptop_bridge.run_laptop_task("open", "code")
    assert "Start-Process 'code'" in seen_cmds[-1][-1]

    laptop_bridge.run_laptop_task("email", "hr@example.com", "Meeting|Hi team")
    assert "mailto:hr%40example.com" in seen_cmds[-1][-1]


def test_tablet_local_non_android(monkeypatch) -> None:
    monkeypatch.setattr(tab_local.shutil, "which", lambda _name: None)
    assert "only available on android" in tab_local.control_tablet("play_media", "Starboy").lower()
    assert "skipped" in tab_local.control_tablet("set_volume", "8").lower()
    assert cfg_mod.is_placeholder("YOUR_GEMINI_API_KEY") is True
    assert cfg_mod.is_placeholder("100.64.0.5") is False
