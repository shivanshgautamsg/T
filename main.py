"""Single-entrypoint FastAPI + WebSocket server for T Personal AI Hub."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.brain import Brain
from core.config import BASE_DIR, is_placeholder, load_config
from core.memory import MemoryStore
from core.scheduler import ReminderScheduler
from core.voice import bluetooth_keepalive_loop, synthesize_speech_b64, transcribe_audio_groq
from skills.laptop_bridge import is_laptop_awake
from skills.phone_bridge import is_phone_reachable

WEB_UI_DIR = BASE_DIR / "web_ui"
PWA_DIR = BASE_DIR / "pwa"


class ChatRequest(BaseModel):
    text: str


class ConnectionManager:
    """Tracks active Smart Display WebSocket connections for replies and proactive reminders."""

    def __init__(self) -> None:
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.active):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.discard(ws)


def create_app(cfg: dict[str, Any] | None = None, memory: MemoryStore | None = None, brain: Brain | None = None) -> FastAPI:
    """Builds the FastAPI application with injected or default config, memory, and brain."""
    active_cfg = cfg or load_config()
    active_memory = memory or MemoryStore(active_cfg.get("memory", {}).get("db_path", "data/t_memory.db"))
    active_brain = brain or Brain(cfg=active_cfg, memory=active_memory)
    ws_manager = ConnectionManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop_event = asyncio.Event()
        scheduler = ReminderScheduler(
            memory=active_memory,
            broadcast_fn=ws_manager.broadcast,
            cfg=active_cfg,
        )
        keepalive_task = asyncio.create_task(bluetooth_keepalive_loop(active_cfg, stop_event))
        scheduler_task = asyncio.create_task(scheduler.run(stop_event))
        try:
            yield
        finally:
            stop_event.set()
            for task in (keepalive_task, scheduler_task):
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass

    application = FastAPI(title="T — Personal AI Hub", version="1.0.0", lifespan=lifespan)
    application.state.cfg = active_cfg
    application.state.memory = active_memory
    application.state.brain = active_brain
    application.state.ws_manager = ws_manager

    if WEB_UI_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(WEB_UI_DIR)), name="static")
    if PWA_DIR.exists():
        application.mount("/pwa", StaticFiles(directory=str(PWA_DIR), html=True), name="pwa")

    @application.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_path = WEB_UI_DIR / "index.html"
        if not html_path.exists():
            return HTMLResponse("<h1>T — Personal AI Hub</h1><p>web_ui/index.html missing.</p>")
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @application.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "assistant": active_cfg.get("assistant_name", "T"),
            "voice": active_cfg.get("voice", {}).get("tts_voice", "en-IN-NeerjaNeural"),
        }

    @application.get("/api/status")
    async def status() -> dict[str, Any]:
        devices = active_cfg.get("devices", {})
        phone_ip = str(devices.get("phone_tailscale_ip", ""))
        laptop_ip = str(devices.get("laptop_tailscale_ip", ""))

        phone_state = (
            "unconfigured"
            if is_placeholder(phone_ip)
            else ("online" if await asyncio.to_thread(is_phone_reachable, 1.0) else "offline")
        )
        laptop_state = (
            "unconfigured"
            if is_placeholder(laptop_ip)
            else ("online" if await asyncio.to_thread(is_laptop_awake, 1.0) else "offline")
        )
        return {
            "assistant": active_cfg.get("assistant_name", "T"),
            "wake_phrase": active_cfg.get("wake_phrase", "hey t"),
            "tts_voice": active_cfg.get("voice", {}).get("tts_voice", "en-IN-NeerjaNeural"),
            "devices": {
                "tab": "online",
                "phone": phone_state,
                "laptop": laptop_state,
            },
            "plugins": active_brain.plugin_registry.list_plugins(),
            "pending_tasks": len(active_memory.list_pending_tasks(status="pending")),
        }

    @application.post("/api/chat")
    async def chat(req: ChatRequest) -> dict[str, Any]:
        reply = await asyncio.to_thread(active_brain.ask, req.text)
        audio_b64 = await synthesize_speech_b64(reply, cfg=active_cfg)
        return {"reply": reply, "audio": audio_b64}

    @application.post("/api/stt")
    async def stt(file: UploadFile = File(...)) -> JSONResponse:
        data = await file.read()
        try:
            transcript = await transcribe_audio_groq(data, filename=file.filename or "audio.webm", cfg=active_cfg)
            return JSONResponse({"transcript": transcript})
        except Exception as exc:
            return JSONResponse({"transcript": "", "error": str(exc)}, status_code=400)

    @application.get("/api/memories")
    async def memories() -> dict[str, Any]:
        return {
            "facts": active_memory.list_facts(limit=50),
            "recent_messages": active_memory.get_recent_messages(limit=20),
            "reminders": active_memory.list_reminders(status=None),
        }

    @application.get("/api/tasks")
    async def tasks() -> dict[str, Any]:
        return {"tasks": active_memory.list_pending_tasks(status=None)}

    @application.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws_manager.connect(ws)
        try:
            while True:
                data = await ws.receive_json()
                user_text = str(data.get("text", "")).strip()
                if not user_text:
                    continue
                await ws.send_json({"state": "thinking", "transcript": user_text})
                reply = await asyncio.to_thread(active_brain.ask, user_text)
                audio_b64 = await synthesize_speech_b64(reply, cfg=active_cfg)
                await ws.send_json(
                    {
                        "state": "speaking",
                        "reply": reply,
                        "audio": audio_b64,
                    }
                )
        except WebSocketDisconnect:
            ws_manager.disconnect(ws)
        except Exception:
            ws_manager.disconnect(ws)

    return application


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = load_config()
    srv = cfg.get("server", {})
    uvicorn.run(
        "main:app",
        host=str(srv.get("host", "0.0.0.0")),
        port=int(srv.get("port", 8000)),
        reload=False,
    )
