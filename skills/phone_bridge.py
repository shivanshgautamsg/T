"""General-purpose primary phone bridge over Tailscale + Tasker HTTP server."""
from __future__ import annotations

import socket
from typing import Any

import requests

from core.config import is_placeholder, load_config


def is_phone_reachable(timeout: float = 2.0) -> bool:
    """Fast TCP reachability check for the primary phone's Tasker endpoint."""
    cfg = load_config()
    devices = cfg.get("devices", {})
    ip = str(devices.get("phone_tailscale_ip", "")).strip()
    port = int(devices.get("phone_tasker_port", 1821))
    if is_placeholder(ip):
        return False
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def _dispatch_to_phone(payload: dict[str, Any]) -> str:
    cfg = load_config()
    devices = cfg.get("devices", {})
    ip = str(devices.get("phone_tailscale_ip", "")).strip()
    port = int(devices.get("phone_tasker_port", 1821))
    token = str(devices.get("phone_auth_token", "")).strip()

    if is_placeholder(ip):
        return "Your phone's Tailscale IP is not configured yet."
    if not is_phone_reachable(timeout=2.0):
        return "Your phone is currently offline or out of reach."

    url = f"http://{ip}:{port}/command"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        res = requests.post(url, json=payload, headers=headers, timeout=4)
        if res.status_code == 200:
            return res.text.strip() or "Done."
        return f"Phone returned status {res.status_code}: {res.text.strip()[:120]}"
    except requests.exceptions.RequestException:
        return "Your phone is currently offline or out of reach."


def make_phone_call(recipient: str) -> str:
    """
    Places a phone call using your primary phone to ANY contact name or raw phone number.

    Args:
        recipient: Spoken contact name (e.g. 'Mom', 'Dr. Sharma') or phone number.
    """
    target = (recipient or "").strip()
    if not target:
        return "Please tell me who to call."
    return _dispatch_to_phone({"action": "call", "recipient": target})


def send_phone_message(recipient: str, platform: str = "whatsapp", message: str = "") -> str:
    """
    Sends a message via 'whatsapp', 'sms', or 'instagram' using your primary phone
    to ANY contact name, phone number, or Instagram handle/display name.

    Args:
        recipient: Contact name, phone number, or Instagram username/display name.
        platform: One of 'whatsapp', 'sms', or 'instagram' (defaults to 'whatsapp').
        message: The exact message text to send.
    """
    target = (recipient or "").strip()
    msg = (message or "").strip()
    plat = (platform or "whatsapp").lower().strip()
    if plat not in {"whatsapp", "sms", "instagram"}:
        return f"Unsupported messaging platform '{platform}'. Use whatsapp, sms, or instagram."
    if not target:
        return "Please tell me who should receive the message."
    if not msg:
        return "Please tell me what message to send."
    return _dispatch_to_phone(
        {
            "action": "message",
            "platform": plat,
            "recipient": target,
            "message": msg,
        }
    )
