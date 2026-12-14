"""General-purpose local Galaxy Tab A controls via Android intents & Termux:API."""
from __future__ import annotations

import shutil
import subprocess


def _resolve_android_package(app_query: str) -> str:
    """Attempts dynamic package name lookup on Android without hardcoded app maps."""
    needle = app_query.strip().lower().replace(" ", "")
    if not needle or not shutil.which("pm"):
        return ""
    res = subprocess.run(
        ["pm", "list", "packages"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if res.returncode != 0:
        return ""
    for line in res.stdout.splitlines():
        pkg = line.removeprefix("package:").strip()
        if needle in pkg.lower():
            return pkg
    return ""


def control_tablet(action: str, query: str) -> str:
    """
    Executes general actions directly on the Galaxy Tab A.

    Args:
        action: One of 'play_media' (songs/videos/podcasts), 'open_app' (any installed app name or URL),
                'set_timer' (duration in seconds), 'set_alarm' (24h time 'HH:MM'), or 'set_volume' (0 to 15).
        query: Song/artist query, app name or URL, timer seconds, alarm time 'HH:MM', or volume level.
    """
    act = (action or "").lower().strip()
    q = (query or "").strip()

    if act == "set_volume":
        termux_vol = shutil.which("termux-volume")
        if not termux_vol:
            return f"Tablet volume command '{q}' skipped (not running inside Termux)."
        try:
            level = max(0, min(15, int(q)))
        except ValueError:
            return f"Invalid volume level '{q}'. Provide a number from 0 to 15."
        subprocess.run([termux_vol, "music", str(level)], check=False)
        return f"Set tablet media volume to {level}."

    am_bin = shutil.which("am")
    if not am_bin:
        return f"Tablet action '{act}' ('{q}') is only available on Android/Termux."

    if act == "play_media":
        subprocess.run(
            [am_bin, "start", "-a", "android.media.action.MEDIA_PLAY_FROM_SEARCH", "-e", "query", q],
            check=False,
        )
        return f"Playing {q} on the tablet."

    if act == "open_app":
        if q.startswith(("http://", "https://")):
            subprocess.run([am_bin, "start", "-a", "android.intent.action.VIEW", "-d", q], check=False)
            return f"Opened {q} on the tablet."

        pkg = _resolve_android_package(q)
        if pkg and shutil.which("monkey"):
            subprocess.run(
                ["monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            return f"Opened {q} on the tablet."

        subprocess.run(
            [
                am_bin,
                "start",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "-e",
                "query",
                q,
            ],
            check=False,
        )
        return f"Attempted to open {q} on the tablet."

    if act == "set_timer":
        try:
            seconds = int(float(q))
        except ValueError:
            return f"Invalid timer duration '{q}'. Provide seconds as a number."
        subprocess.run(
            [
                am_bin,
                "start",
                "-a",
                "android.intent.action.SET_TIMER",
                "--ei",
                "android.intent.extra.alarm.LENGTH",
                str(seconds),
                "--ez",
                "android.intent.extra.alarm.SKIP_UI",
                "true",
            ],
            check=False,
        )
        return f"Timer set for {seconds} seconds."

    if act == "set_alarm":
        try:
            hour_s, minute_s = q.split(":", 1)
            hour, minute = int(hour_s), int(minute_s)
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError
        except ValueError:
            return f"Invalid alarm time '{q}'. Use 24-hour 'HH:MM' format."
        subprocess.run(
            [
                am_bin,
                "start",
                "-a",
                "android.intent.action.SET_ALARM",
                "--ei",
                "android.intent.extra.alarm.HOUR",
                str(hour),
                "--ei",
                "android.intent.extra.alarm.MINUTES",
                str(minute),
                "--ez",
                "android.intent.extra.alarm.SKIP_UI",
                "true",
            ],
            check=False,
        )
        return f"Alarm set for {hour:02d}:{minute:02d}."

    return f"Unsupported tablet action '{action}'."
