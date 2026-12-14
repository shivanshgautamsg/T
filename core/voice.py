"""Female Edge-TTS synthesis, Groq Whisper STT, and Zebronics ZEB-COUNTY 6 Bluetooth keep-alive."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Optional

import edge_tts
import httpx

from core.config import is_placeholder, load_config

KEEPALIVE_WAV_PATH = Path(tempfile.gettempdir()) / "t_keepalive.wav"


def ensure_keepalive_wav(path: Path = KEEPALIVE_WAV_PATH) -> Path:
    """Creates a 0.2s near-silent 1Hz mono PCM WAV file to keep Bluetooth speakers awake."""
    if path.exists():
        return path
    sample_rate = 16000
    n_samples = int(sample_rate * 0.2)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_samples, *([1] * n_samples)))
    return path


def is_bluetooth_audio_connected() -> bool:
    """
    Returns True if a Bluetooth A2DP speaker is currently connected on Termux.
    Falls back conservatively to True when `termux-audio-info` is unavailable inside Termux
    (and False if not running in Termux).
    """
    if not shutil.which("termux-media-player"):
        return False
    audio_info_bin = shutil.which("termux-audio-info")
    if not audio_info_bin:
        return True
    try:
        res = subprocess.run(
            [audio_info_bin],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return True
        data = json.loads(res.stdout)
        return bool(data.get("BLUETOOTH_A2DP_IS_ON", False))
    except Exception:
        return True


async def bluetooth_keepalive_loop(cfg: Optional[dict[str, Any]], stop_event: asyncio.Event) -> None:
    """
    Prevents Zebronics ZEB-COUNTY 6 auto-shutoff during long idle periods.
    Plays an inaudible pulse via `termux-media-player` only while Bluetooth A2DP audio is connected.
    """
    config = cfg or load_config()
    interval = int(config.get("voice", {}).get("bluetooth_keepalive_seconds", 240))
    if interval <= 0:
        return

    termux_player = shutil.which("termux-media-player")
    if not termux_player:
        # Running on desktop/non-Termux host: keepalive is a no-op
        await stop_event.wait()
        return

    wav_path = ensure_keepalive_wav()
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break
        except asyncio.TimeoutError:
            if not is_bluetooth_audio_connected():
                continue
            subprocess.run(
                [termux_player, "play", str(wav_path)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


async def synthesize_speech_b64(text: str, cfg: Optional[dict[str, Any]] = None) -> str:
    """
    Synthesizes spoken female audio via Edge-TTS and returns base64-encoded MP3.
    Returns '' gracefully if text is empty or network/TTS synthesis fails.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return ""

    config = cfg or load_config()
    voice_cfg = config.get("voice", {})
    voice = voice_cfg.get("tts_voice", "en-IN-NeerjaNeural")
    rate = voice_cfg.get("tts_rate", "+5%")
    pitch = voice_cfg.get("tts_pitch", "+0Hz")

    try:
        communicate = edge_tts.Communicate(cleaned, voice=voice, rate=rate, pitch=pitch)
        buf = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                buf.write(chunk["data"])
        audio_bytes = buf.getvalue()
        return base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else ""
    except Exception:
        return ""


async def transcribe_audio_groq(
    audio_bytes: bytes,
    filename: str = "audio.webm",
    cfg: Optional[dict[str, Any]] = None,
) -> str:
    """Transcribes an audio clip via Groq Whisper (~200ms) when Web Speech API is unavailable."""
    config = cfg or load_config()
    llm_cfg = config.get("llm", {})
    api_key = llm_cfg.get("groq_api_key", "")
    if is_placeholder(api_key):
        raise RuntimeError("Groq API key is not configured for server-side STT.")

    model = llm_cfg.get("groq_stt_model", "whisper-large-v3-turbo")
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (filename, audio_bytes, "application/octet-stream")},
            data={"model": model, "language": "en"},
        )
        resp.raise_for_status()
        payload = resp.json()
        return str(payload.get("text", "")).strip()
