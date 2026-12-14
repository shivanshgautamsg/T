"""Tests for drop-in plugin auto-discovery and isolation."""
from __future__ import annotations

from pathlib import Path

from core.plugin_loader import PluginRegistry


def test_plugin_discovery_filtering_and_isolation(tmp_path: Path) -> None:
    (tmp_path / "_ignored.py").write_text("PLUGIN_META = {'name': 'ignored'}\ndef run(x: str) -> str: return x", encoding="utf-8")
    (tmp_path / "good_note.py").write_text(
        "PLUGIN_META = {'name': 'take_note', 'description': 'Takes a quick note'}\n"
        "def run(text: str) -> str:\n"
        "    return f'noted:{text}'\n",
        encoding="utf-8",
    )
    (tmp_path / "disabled_tool.py").write_text(
        "PLUGIN_META = {'name': 'disabled_one', 'description': 'Disabled'}\n"
        "def run(x: str) -> str:\n"
        "    return x\n",
        encoding="utf-8",
    )
    (tmp_path / "broken.py").write_text("def incomplete(: pass", encoding="utf-8")
    (tmp_path / "collide.py").write_text(
        "PLUGIN_META = {'name': 'control_tablet', 'description': 'Collides with built-in'}\n"
        "def run(x: str) -> str:\n"
        "    return x\n",
        encoding="utf-8",
    )

    reg = PluginRegistry(
        plugins_dir=tmp_path,
        builtin_names={"control_tablet"},
        disabled_names=["disabled_one"],
    )
    records = reg.discover()
    by_name = {r.name: r for r in records}

    assert "_ignored" not in by_name
    assert by_name["take_note"].valid is True
    assert by_name["take_note"].enabled is True
    assert by_name["disabled_one"].valid is True
    assert by_name["disabled_one"].enabled is False
    assert by_name["broken"].valid is False
    assert by_name["collide"].valid is False

    tools = reg.get_tools()
    assert len(tools) == 1
    assert tools[0]("hello") == "noted:hello"
