"""Lightweight token-protected HTTP laptop agent for T's Zero-Termux PWA."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shlex
import subprocess
import urllib.parse

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.config import load_config


class LaptopTaskRequest(BaseModel):
    task_type: str = "shell"
    target: str = ""
    extra: str = ""


def _get_agent_token() -> str:
    env_tok = os.environ.get("LAPTOP_AGENT_TOKEN", "").strip()
    if env_tok:
        return env_tok
    cfg = load_config()
    return str(cfg.get("devices", {}).get("laptop_agent_token", "")).strip()


def _quote_ps(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _execute_local_task(task_type: str, target: str, extra: str = "") -> str:
    kind = (task_type or "shell").lower().strip()
    tgt = (target or "").strip()
    system = platform.system().lower()
    is_win = system.startswith("win")
    is_mac = system == "darwin"

    if kind == "read_file":
        p = Path(tgt).expanduser()
        if not p.exists():
            return f"File not found: {p}"
        return p.read_text(encoding="utf-8", errors="replace")[:1500]

    if kind == "open":
        if is_win:
            cmd = ["powershell", "-NoProfile", "-Command", f"Start-Process {_quote_ps(tgt)}"]
        elif is_mac:
            cmd = ["open", tgt]
        else:
            cmd = ["xdg-open", tgt]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
        return (res.stdout or res.stderr).strip()[:1000] or f"Opened {tgt}."

    if kind == "email":
        subj, body = (extra.split("|", 1) + [""])[:2]
        mailto = (
            f"mailto:{urllib.parse.quote(tgt)}"
            f"?subject={urllib.parse.quote(subj)}&body={urllib.parse.quote(body)}"
        )
        if is_win:
            cmd = ["powershell", "-NoProfile", "-Command", f"Start-Process {_quote_ps(mailto)}"]
        elif is_mac:
            cmd = ["open", mailto]
        else:
            cmd = ["xdg-open", mailto]
        subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
        return f"Opened email draft to {tgt}."

    if kind == "find_file":
        if is_win:
            pattern = f"*{tgt}*"
            ps_cmd = (
                f"Get-ChildItem -Path $HOME -Filter {_quote_ps(pattern)} -Recurse -ErrorAction SilentlyContinue "
                "| Select-Object -First 10 -ExpandProperty FullName"
            )
            cmd = ["powershell", "-NoProfile", "-Command", ps_cmd]
        else:
            cmd = ["sh", "-c", f"find ~ -iname {shlex.quote('*' + tgt + '*')} 2>/dev/null | head -n 10"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        return (res.stdout or res.stderr).strip()[:1500] or f"No files matched '{tgt}'."

    if kind == "system_status":
        if is_win:
            ps_cmd = (
                "$os=Get-CimInstance Win32_OperatingSystem; "
                "$disk=Get-PSDrive C; "
                "Write-Output ('FreeRAM_MB=' + [math]::Round($os.FreePhysicalMemory/1024) + "
                "' TotalRAM_MB=' + [math]::Round($os.TotalVisibleMemorySize/1024) + "
                "' DiskFree_GB=' + [math]::Round($disk.Free/1GB,1))"
            )
            cmd = ["powershell", "-NoProfile", "-Command", ps_cmd]
        else:
            cmd = ["sh", "-c", "uptime; df -h ~ | tail -n 1"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
        return (res.stdout or res.stderr).strip()[:1000] or "Status unavailable."

    # Default: shell command
    if is_win:
        cmd = ["powershell", "-NoProfile", "-Command", tgt]
    else:
        cmd = ["sh", "-c", tgt]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    output = (res.stdout or res.stderr).strip()
    if res.returncode != 0 and not output:
        return f"Command failed with exit code {res.returncode}."
    return output[:1500] or "Done on your laptop."


def create_agent_app() -> FastAPI:
    agent = FastAPI(title="T Laptop Agent", version="1.0.0")
    agent.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @agent.get("/health")
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "device": "laptop",
            "os": platform.system().lower(),
        }

    @agent.post("/task")
    async def run_task(
        req: LaptopTaskRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, str]:
        expected = _get_agent_token()
        if expected:
            supplied = (authorization or "").strip()
            if supplied != f"Bearer {expected}":
                raise HTTPException(status_code=401, detail="Invalid or missing Bearer token.")
        try:
            output = _execute_local_task(req.task_type, req.target, req.extra)
            return {"status": "ok", "output": output}
        except subprocess.TimeoutExpired:
            raise HTTPException(status_code=504, detail="Command timed out on laptop.")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    return agent


app = create_agent_app()

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("LAPTOP_AGENT_PORT", "8765"))
    uvicorn.run("laptop_agent:app", host="127.0.0.1", port=port, reload=False)
