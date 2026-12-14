"""Tests for SQLite tiered memory store."""
from __future__ import annotations

import time
from pathlib import Path

from core.memory import MemoryStore


def test_working_history_trim(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "mem.db")
    try:
        for i in range(10):
            store.add_message("user", f"msg-{i}", limit=4)
        recent = store.get_recent_messages(limit=10)
        assert [m["content"] for m in recent] == ["msg-6", "msg-7", "msg-8", "msg-9"]

        store.clear_messages()
        assert store.get_recent_messages() == []
    finally:
        store.close()


def test_facts_upsert_recall_and_delete(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "mem.db")
    try:
        store.remember_fact("Speaker", "Zebronics ZEB-COUNTY 6", category="hardware")
        store.remember_fact("speaker", "ZEB-COUNTY 6 Bluetooth", category="hardware")

        hits = store.recall_facts("county")
        assert len(hits) == 1
        assert hits[0]["value"] == "ZEB-COUNTY 6 Bluetooth"

        assert store.delete_fact("speaker") is True
        assert store.delete_fact("speaker") is False
        assert store.list_facts() == []
    finally:
        store.close()


def test_pending_tasks_and_reminders(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "mem.db")
    try:
        tid = store.queue_task("laptop", "shell", {"details": "git status"})
        pending = store.list_pending_tasks(status="pending")
        assert len(pending) == 1
        assert pending[0]["id"] == tid
        assert pending[0]["payload"]["details"] == "git status"

        assert store.update_task_status(tid, "done", "clean") is True
        assert store.list_pending_tasks(status="pending") == []

        now = time.time()
        rid_due = store.add_reminder("Drink water", now - 10)
        _ = store.add_reminder("Evening walk", now + 600)
        due = store.get_due_reminders(now=now)
        assert [r["id"] for r in due] == [rid_due]
        assert store.mark_reminder_fired(rid_due) is True
        assert store.get_due_reminders(now=now) == []
    finally:
        store.close()
