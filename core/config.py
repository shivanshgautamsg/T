"""Configuration loading, defaults, and environment overrides for T."""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any, Optional

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_CONFIG: dict[str, Any] = {
    "assistant_name": "T",
    "wake_phrase": "hey t",
    "llm": {
        "provider": "gemini",
        "gemini_api_key": "YOUR_GEMINI_API_KEY",
        "gemini_model": "gemini-2.5-flash",
        "groq_api_key": "YOUR_GROQ_API_KEY",
        "groq_model": "llama-3.3-70b-versatile",
        "groq_stt_model": "whisper-large-v3-turbo",
        "openai_base_url": "https://api.groq.com/openai/v1",
        "temperature": 0.3,
    },
    "voice": {
        "tts_voice": "en-IN-NeerjaNeural",
        "tts_rate": "+5%",
        "tts_pitch": "+0Hz",
        "bluetooth_keepalive_seconds": 240,
    },
    "devices": {
        "phone_tailscale_ip": "100.x.y.1",
        "phone_tasker_port": 1821,
        "phone_auth_token": "",
        "laptop_tailscale_ip": "100.x.y.2",
        "laptop_user": "YOUR_LAPTOP_USERNAME",
        "laptop_os": "windows",
        "laptop_ssh_port": 22,
    },
    "server": {
        "host": "0.0.0.0",
        "port": 8000,
    },
    "memory": {
        "db_path": "data/t_memory.db",
        "working_history_limit": 16,
    },
    "plugins": {
        "enabled": True,
        "disabled": [],
    },
}

_CACHED_CONFIG: Optional[dict[str, Any]] = None


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merges override values into a copy of base."""
    result = copy.deepcopy(base)
    for key, val in (override or {}).items():
        if isinstance(val, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], val)
        elif val is not None:
            result[key] = val
    return result


def is_placeholder(value: Any) -> bool:
    """Returns True if a config value is empty or an unconfigured template placeholder."""
    if value is None:
        return True
    text = str(value).strip()
    if not text:
        return True
    upper = text.upper()
    if upper.startswith("YOUR_") or "X.Y" in upper:
        return True
    return False


def _apply_env_overrides(cfg: dict[str, Any]) -> dict[str, Any]:
    """Applies environment variable overrides cleanly over file config."""
    env_map = [
        ("GEMINI_API_KEY", ("llm", "gemini_api_key"), str),
        ("GROQ_API_KEY", ("llm", "groq_api_key"), str),
        ("LLM_PROVIDER", ("llm", "provider"), str),
        ("TTS_VOICE", ("voice", "tts_voice"), str),
        ("PHONE_TAILSCALE_IP", ("devices", "phone_tailscale_ip"), str),
        ("PHONE_TASKER_PORT", ("devices", "phone_tasker_port"), int),
        ("PHONE_AUTH_TOKEN", ("devices", "phone_auth_token"), str),
        ("LAPTOP_TAILSCALE_IP", ("devices", "laptop_tailscale_ip"), str),
        ("LAPTOP_USER", ("devices", "laptop_user"), str),
        ("LAPTOP_OS", ("devices", "laptop_os"), str),
        ("LAPTOP_SSH_PORT", ("devices", "laptop_ssh_port"), int),
        ("T_DB_PATH", ("memory", "db_path"), str),
    ]
    for env_name, (section, key), caster in env_map:
        raw = os.environ.get(env_name)
        if raw is not None and raw.strip() != "":
            try:
                cfg[section][key] = caster(raw.strip())
            except ValueError:
                pass
    return cfg


def load_config(path: Optional[str] = None, force_reload: bool = False) -> dict[str, Any]:
    """Loads configuration from config.yaml (or fallback) plus environment overrides."""
    global _CACHED_CONFIG
    if _CACHED_CONFIG is not None and not force_reload and path is None:
        return _CACHED_CONFIG

    explicit_path = path or os.environ.get("T_CONFIG_PATH")
    candidates = (
        [Path(explicit_path)]
        if explicit_path
        else [BASE_DIR / "config.yaml", BASE_DIR / "config.example.yaml"]
    )

    loaded_data: dict[str, Any] = {}
    for candidate in candidates:
        if candidate.exists():
            with candidate.open("r", encoding="utf-8") as fh:
                parsed = yaml.safe_load(fh)
                if isinstance(parsed, dict):
                    loaded_data = parsed
            break

    merged = _deep_merge(DEFAULT_CONFIG, loaded_data)
    merged = _apply_env_overrides(merged)

    if path is None:
        _CACHED_CONFIG = merged
    return merged


def reload_config(path: Optional[str] = None) -> dict[str, Any]:
    """Clears cached configuration and reloads from disk and environment."""
    return load_config(path=path, force_reload=True)
