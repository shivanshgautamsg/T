"""Lightweight SQLite tiered memory store adapted from modelscope/ultron."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional


class MemoryStore:
    """Thread-safe SQLite storage for chat history, long-term facts, offline task queue, and reminders."""

    def __init__(self, db_path: str | Path = "data/t_memory.db") -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT NOT NULL UNIQUE,
                    value TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pending_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL,
                    completed_at REAL,
                    result TEXT
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        """Closes the underlying SQLite connection cleanly."""
        with self._lock:
            self._conn.close()

    # --- Working Conversation Memory ---

    def add_message(self, role: str, content: str, limit: int = 16) -> int:
        """Appends a chat turn and trims working memory beyond `limit`."""
        now = time.time()
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                (role, content, now),
            )
            row_id = int(cur.lastrowid)
            if limit > 0:
                cur.execute(
                    """
                    DELETE FROM messages
                    WHERE id NOT IN (
                        SELECT id FROM messages ORDER BY id DESC LIMIT ?
                    )
                    """,
                    (limit,),
                )
            self._conn.commit()
            return row_id

    def get_recent_messages(self, limit: int = 16) -> list[dict[str, Any]]:
        """Returns recent messages in chronological order."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, role, content, created_at
                FROM messages
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_messages(self) -> None:
        """Clears working conversation history."""
        with self._lock:
            self._conn.execute("DELETE FROM messages")
            self._conn.commit()

    # --- Long-Term Persistent Facts ---

    def remember_fact(self, key: str, value: str, category: str = "general") -> None:
        """Upserts a long-term fact normalized by lowercase key."""
        norm_key = key.strip().lower()
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO facts (key, value, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    category = excluded.category,
                    updated_at = excluded.updated_at
                """,
                (norm_key, value.strip(), category.strip().lower() or "general", now),
            )
            self._conn.commit()

    def recall_facts(self, query: str = "", limit: int = 20) -> list[dict[str, Any]]:
        """Searches stored facts by substring across key, value, and category."""
        q = query.strip().lower()
        with self._lock:
            if not q:
                rows = self._conn.execute(
                    "SELECT id, key, value, category, updated_at FROM facts ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                pattern = f"%{q}%"
                rows = self._conn.execute(
                    """
                    SELECT id, key, value, category, updated_at
                    FROM facts
                    WHERE LOWER(key) LIKE ? OR LOWER(value) LIKE ? OR LOWER(category) LIKE ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (pattern, pattern, pattern, limit),
                ).fetchall()
        return [dict(r) for r in rows]

    def list_facts(self, limit: int = 50) -> list[dict[str, Any]]:
        """Lists stored long-term facts ordered by most recently updated."""
        return self.recall_facts("", limit=limit)

    def delete_fact(self, key: str) -> bool:
        """Deletes a long-term fact by key. Returns True if removed."""
        norm_key = key.strip().lower()
        with self._lock:
            cur = self._conn.execute("DELETE FROM facts WHERE key = ?", (norm_key,))
            self._conn.commit()
            return cur.rowcount > 0

    # --- Offline Pending Tasks Queue ---

    def queue_task(self, device: str, action: str, payload: dict[str, Any]) -> int:
        """Queues a task for a currently offline phone or laptop."""
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO pending_tasks (device, action, payload_json, status, created_at)
                VALUES (?, ?, ?, 'pending', ?)
                """,
                (device.strip().lower(), action.strip(), json.dumps(payload), now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_pending_tasks(self, status: Optional[str] = "pending") -> list[dict[str, Any]]:
        """Lists queued remote tasks filtered by status (or all if status is None)."""
        with self._lock:
            if status is None:
                rows = self._conn.execute(
                    "SELECT * FROM pending_tasks ORDER BY id ASC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM pending_tasks WHERE status = ? ORDER BY id ASC",
                    (status,),
                ).fetchall()
        items = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item["payload_json"])
            except Exception:
                item["payload"] = {}
            items.append(item)
        return items

    def update_task_status(self, task_id: int, status: str, result: str = "") -> bool:
        """Updates a queued task status ('pending', 'done', 'failed', 'cancelled')."""
        allowed = {"pending", "done", "failed", "cancelled"}
        norm_status = status.strip().lower()
        if norm_status not in allowed:
            raise ValueError(f"Unsupported task status: {status}")
        completed_at = time.time() if norm_status in {"done", "failed", "cancelled"} else None
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE pending_tasks
                SET status = ?, completed_at = ?, result = ?
                WHERE id = ?
                """,
                (norm_status, completed_at, result, task_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # --- Local Reminders ---

    def add_reminder(self, text: str, due_at: float) -> int:
        """Schedules a local reminder at unix timestamp `due_at`."""
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO reminders (text, due_at, status, created_at) VALUES (?, ?, 'pending', ?)",
                (text.strip(), float(due_at), now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_due_reminders(self, now: Optional[float] = None) -> list[dict[str, Any]]:
        """Returns pending reminders whose due_at <= now."""
        ts = time.time() if now is None else float(now)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, text, due_at, status, created_at
                FROM reminders
                WHERE status = 'pending' AND due_at <= ?
                ORDER BY due_at ASC
                """,
                (ts,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_reminder_fired(self, reminder_id: int) -> bool:
        """Marks a reminder as fired so it will not trigger again."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE reminders SET status = 'fired' WHERE id = ?",
                (reminder_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def list_reminders(self, status: Optional[str] = "pending") -> list[dict[str, Any]]:
        """Lists reminders filtered by status (or all if None)."""
        with self._lock:
            if status is None:
                rows = self._conn.execute("SELECT * FROM reminders ORDER BY due_at ASC").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM reminders WHERE status = ? ORDER BY due_at ASC",
                    (status,),
                ).fetchall()
        return [dict(r) for r in rows]
