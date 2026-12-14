"""Standalone hub tools for time, weather, quick search, memory, reminders, and task queueing."""
from __future__ import annotations

from datetime import datetime
import time
import urllib.parse

import requests

from core.memory import MemoryStore


def build_general_tools(memory: MemoryStore):
    """Creates tool callables bound to the active `MemoryStore` instance."""

    def get_current_datetime() -> str:
        """Returns the current local date, day of week, and time on the Tab A hub."""
        return datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")

    def get_weather(location: str) -> str:
        """Fetches current weather conditions for any city or location."""
        loc = (location or "").strip()
        if not loc:
            return "Please specify a location for the weather."
        url = f"https://wttr.in/{urllib.parse.quote(loc)}?format=j1"
        try:
            resp = requests.get(url, timeout=5, headers={"User-Agent": "T-SmartHub/1.0"})
            resp.raise_for_status()
            data = resp.json()
            cur = data["current_condition"][0]
            temp_c = cur.get("temp_C", "?")
            feels = cur.get("FeelsLikeC", "?")
            desc = cur.get("weatherDesc", [{}])[0].get("value", "Unknown")
            humidity = cur.get("humidity", "?")
            return f"Weather in {loc}: {desc}, {temp_c}°C (feels like {feels}°C), humidity {humidity}%."
        except Exception:
            return f"Could not fetch weather for {loc} right now."

    def web_search(query: str) -> str:
        """Looks up a concise factual summary for a general web query via DuckDuckGo."""
        q = (query or "").strip()
        if not q:
            return "Please provide a search query."
        try:
            resp = requests.get(
                "https://api.duckduckgo.com/",
                params={"q": q, "format": "json", "no_html": "1", "skip_disambig": "1"},
                timeout=5,
            )
            resp.raise_for_status()
            data = resp.json()
            abstract = (data.get("AbstractText") or "").strip()
            if abstract:
                return abstract[:500]
            topics = data.get("RelatedTopics") or []
            for topic in topics:
                if isinstance(topic, dict) and topic.get("Text"):
                    return str(topic["Text"])[:500]
            return f"No instant summary found for '{q}'."
        except Exception:
            return f"Web search for '{q}' is unavailable right now."

    def remember_fact(key: str, value: str, category: str = "general") -> str:
        """Saves a long-term personal fact, preference, or note to T's persistent memory."""
        if not key.strip() or not value.strip():
            return "Both key and value are required to store a memory."
        memory.remember_fact(key=key, value=value, category=category)
        return f"Remembered {key.strip()}: {value.strip()}."

    def recall_memories(query: str = "") -> str:
        """Searches T's persistent long-term memory for saved facts matching `query`."""
        facts = memory.recall_facts(query=query, limit=10)
        if not facts:
            return "No matching memories found."
        return "; ".join(f"{f['key']}: {f['value']}" for f in facts)

    def set_reminder(message: str, minutes_from_now: int) -> str:
        """Schedules a spoken reminder on T after `minutes_from_now` minutes."""
        msg = (message or "").strip()
        if not msg:
            return "Please say what you want to be reminded about."
        mins = max(1, int(minutes_from_now))
        due_at = time.time() + mins * 60
        memory.add_reminder(msg, due_at)
        return f"Reminder set for {mins} minute{'s' if mins != 1 else ''} from now: {msg}."

    def queue_offline_task(device: str, action: str, details: str) -> str:
        """Queues a task for 'laptop' or 'phone' when the target device is currently offline."""
        dev = (device or "").strip().lower()
        if dev not in {"laptop", "phone"}:
            return "Device must be 'laptop' or 'phone'."
        task_id = memory.queue_task(dev, action, {"details": details})
        return f"Queued task #{task_id} for your {dev}: {action} ({details})."

    def list_pending_tasks() -> str:
        """Lists pending tasks queued for offline devices."""
        tasks = memory.list_pending_tasks(status="pending")
        if not tasks:
            return "There are no pending tasks in the queue."
        return "; ".join(
            f"#{t['id']} [{t['device']}] {t['action']}: {t['payload'].get('details', '')}"
            for t in tasks
        )

    return [
        get_current_datetime,
        get_weather,
        web_search,
        remember_fact,
        recall_memories,
        set_reminder,
        queue_offline_task,
        list_pending_tasks,
    ]
