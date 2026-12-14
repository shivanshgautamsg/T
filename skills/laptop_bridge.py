"""General-purpose laptop bridge over Tailscale SSH (inspired by AbuZar-Ansarii/Ultron)."""
from __future__ import annotations

import shlex
import socket
import subprocess
import urllib.parse

from core.config import is_placeholder, load_config


def is_laptop_awake(timeout: float = 2.0) -> bool:
    """Fast TCP reachability check for the laptop's SSH port over Tailscale."""
    cfg = load_config()
    devices = cfg.get("devices", {})
    ip = str(devices.get("laptop_tailscale_ip", "")).strip()
    port = int(devices.get("laptop_ssh_port", 22))
    if is_placeholder(ip):
        return False
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def _run_ssh(remote_cmd: str, timeout: int = 20) -> str:
    cfg = load_config()
    devices = cfg.get("devices", {})
    ip = str(devices.get("laptop_tailscale_ip", "")).strip()
    user = str(devices.get("laptop_user", "")).strip()
    port = int(devices.get("laptop_ssh_port", 22))

    if is_placeholder(ip) or is_placeholder(user):
        return "Your laptop Tailscale IP or username is not configured yet."

    cmd = [
        "ssh",
        "-p",
        str(port),
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=3",
        "-o",
        "StrictHostKeyChecking=accept-new",
        f"{user}@{ip}",
        remote_cmd,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return "The command on your laptop timed out."
    except FileNotFoundError:
        return "SSH client is not installed on this device."

    output = (result.stdout or result.stderr or "").strip()
    if result.returncode != 0 and not output:
        return f"Laptop command failed with exit code {result.returncode}."
    return output[:1500] if output else "Done on your laptop."


def _quote_ps(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def run_laptop_task(task_type: str, target: str, extra: str = "") -> str:
    """
    Executes ANY general task on your laptop over Tailscale SSH when awake.

    Args:
        task_type: One of:
            - 'shell': Runs any terminal/PowerShell/Bash command or code (`target` = command).
            - 'open': Opens any app, file, folder, or URL (`target` = name/path/URL).
            - 'email': Opens a composed email draft in the laptop's mail client (`target` = recipient email, `extra` = 'Subject|Body').
            - 'find_file': Searches user directories for files matching `target`.
            - 'read_file': Reads up to 1500 characters from file path `target`.
            - 'system_status': Returns OS, disk, and memory usage (`target` can be empty).
        target: Command, file/app/URL, email address, or search pattern.
        extra: Optional 'Subject|Body' when `task_type='email'`.
    """
    cfg = load_config()
    devices = cfg.get("devices", {})
    ip = str(devices.get("laptop_tailscale_ip", "")).strip()
    user = str(devices.get("laptop_user", "")).strip()
    laptop_os = str(devices.get("laptop_os", "windows")).lower().strip()

    if is_placeholder(ip) or is_placeholder(user):
        return "Your laptop Tailscale IP or username is not configured yet."
    if not is_laptop_awake(timeout=2.0):
        return "Your laptop is currently asleep or offline."

    kind = (task_type or "shell").lower().strip()
    tgt = (target or "").strip()

    if kind == "open":
        if laptop_os == "windows":
            remote_cmd = f'powershell -NoProfile -Command "Start-Process {_quote_ps(tgt)}"'
        elif laptop_os == "mac":
            remote_cmd = f"open {shlex.quote(tgt)}"
        else:
            remote_cmd = f"xdg-open {shlex.quote(tgt)}"

    elif kind == "email":
        subj, body = (extra.split("|", 1) + [""])[:2]
        mailto = (
            f"mailto:{urllib.parse.quote(tgt)}"
            f"?subject={urllib.parse.quote(subj)}&body={urllib.parse.quote(body)}"
        )
        if laptop_os == "windows":
            remote_cmd = f'powershell -NoProfile -Command "Start-Process {_quote_ps(mailto)}"'
        elif laptop_os == "mac":
            remote_cmd = f"open {shlex.quote(mailto)}"
        else:
            remote_cmd = f"xdg-open {shlex.quote(mailto)}"

    elif kind == "find_file":
        if laptop_os == "windows":
            pattern = f"*{tgt}*"
            remote_cmd = (
                'powershell -NoProfile -Command "'
                f'Get-ChildItem -Path $HOME -Filter {_quote_ps(pattern)} -Recurse -ErrorAction SilentlyContinue '
                '| Select-Object -First 10 -ExpandProperty FullName"'
            )
        else:
            remote_cmd = f"find ~ -iname {shlex.quote('*' + tgt + '*')} 2>/dev/null | head -n 10"

    elif kind == "read_file":
        if laptop_os == "windows":
            remote_cmd = (
                'powershell -NoProfile -Command "'
                f'Get-Content -Path {_quote_ps(tgt)} -TotalCount 60 -ErrorAction Stop"'
            )
        else:
            remote_cmd = f"head -n 60 {shlex.quote(tgt)}"

    elif kind == "system_status":
        if laptop_os == "windows":
            remote_cmd = (
                'powershell -NoProfile -Command "'
                "$os=Get-CimInstance Win32_OperatingSystem; "
                "$disk=Get-PSDrive C; "
                "Write-Output ('FreeRAM_MB=' + [math]::Round($os.FreePhysicalMemory/1024) + "
                "' TotalRAM_MB=' + [math]::Round($os.TotalVisibleMemorySize/1024) + "
                "' DiskFree_GB=' + [math]::Round($disk.Free/1GB,1))\""
            )
        else:
            remote_cmd = "uptime; df -h ~ | tail -n 1"

    else:
        remote_cmd = tgt

    return _run_ssh(remote_cmd)
