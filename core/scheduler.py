"""Lightweight async reminder scheduler adapted from open-jarvis/openjarvis."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Optional

from core.memory import MemoryStore
from core.voice import synthesize_speech_b64


class ReminderScheduler:
    """Polls SQLite reminders periodically and broadcasts due announcements to the display."""

    def __init__(
        self,
        memory: MemoryStore,
        broadcast_fn: Callable[[dict[str, Any]], Awaitable[None]],
        cfg: Optional[dict[str, Any]] = None,
        poll_seconds: float = 15.0,
    ) -> None:
        self.memory = memory
        self.broadcast_fn = broadcast_fn
        self.cfg = cfg
        self.poll_seconds = poll_seconds

    async def check_once(self) -> int:
        """Checks for due reminders once, fires announcements, and returns fired count."""
        due_items = self.memory.get_due_reminders()
        fired = 0
        for item in due_items:
            self.memory.mark_reminder_fired(int(item["id"]))
            spoken = f"Reminder: {item['text']}"
            audio_b64 = await synthesize_speech_b64(spoken, cfg=self.cfg)
            await self.broadcast_fn(
                {
                    "state": "reminder",
                    "reply": spoken,
                    "audio": audio_b64,
                }
            )
            fired += 1
        return fired

    async def run(self, stop_event: asyncio.Event) -> None:
        """Continuously polls due reminders until stop_event is set."""
        while not stop_event.is_set():
            try:
                await self.check_once()
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self.poll_seconds)
                break
            except asyncio.TimeoutError:
                continue
