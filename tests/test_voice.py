"""Tests for speaker-aware Bluetooth keep-alive detection."""
from __future__ import annotations

from types import SimpleNamespace

from core import voice


def test_bluetooth_audio_detection_non_termux(monkeypatch) -> None:
    monkeypatch.setattr(voice.shutil, "which", lambda _name: None)
    assert voice.is_bluetooth_audio_connected() is False


def test_bluetooth_audio_detection_connected_and_disconnected(monkeypatch) -> None:
    monkeypatch.setattr(
        voice.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in {"termux-media-player", "termux-audio-info"} else None,
    )

    monkeypatch.setattr(
        voice.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout='{"BLUETOOTH_A2DP_IS_ON": false, "WIREDHEADSET_IS_CONNECTED": false}',
        ),
    )
    assert voice.is_bluetooth_audio_connected() is False

    monkeypatch.setattr(
        voice.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout='{"BLUETOOTH_A2DP_IS_ON": true}',
        ),
    )
    assert voice.is_bluetooth_audio_connected() is True


def test_bluetooth_audio_detection_without_audio_info(monkeypatch) -> None:
    monkeypatch.setattr(
        voice.shutil,
        "which",
        lambda name: "/usr/bin/termux-media-player" if name == "termux-media-player" else None,
    )
    assert voice.is_bluetooth_audio_connected() is True
