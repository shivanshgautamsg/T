"""Drop-in plugin auto-discovery registry adapted from ProjectJarvisTech/ULTRON-main."""
from __future__ import annotations

import importlib.util
import inspect
import re
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")


@dataclass
class PluginRecord:
    """Metadata and callable tool handle(s) for a discovered plugin module."""

    name: str
    description: str = ""
    file: str = ""
    enabled: bool = True
    valid: bool = False
    error: str = ""
    tools: list[Callable[..., Any]] = field(default_factory=list)


class PluginRegistry:
    """Discovers and manages user plugins inside `plugins/` without crashing T on errors."""

    def __init__(
        self,
        plugins_dir: str | Path = "plugins",
        builtin_names: Optional[Iterable[str]] = None,
        disabled_names: Optional[Iterable[str]] = None,
        plugins_enabled: bool = True,
    ) -> None:
        self.plugins_dir = Path(plugins_dir)
        self.builtin_names = set(builtin_names or ())
        self.disabled_names = {str(n).strip().lower() for n in (disabled_names or ())}
        self.plugins_enabled = plugins_enabled
        self.records: list[PluginRecord] = []

    def discover(self) -> list[PluginRecord]:
        """Scans `plugins/*.py` (excluding `_`-prefixed files) and validates exports."""
        self.records = []
        if not self.plugins_enabled or not self.plugins_dir.exists():
            return self.records

        seen_tool_names = set(self.builtin_names)

        for file_path in sorted(self.plugins_dir.glob("*.py")):
            if file_path.name.startswith("_"):
                continue

            module_name = f"t_plugin_{file_path.stem}"
            try:
                spec = importlib.util.spec_from_file_location(module_name, file_path)
                if spec is None or spec.loader is None:
                    raise ImportError(f"Could not create module spec for {file_path.name}")
                mod = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = mod
                spec.loader.exec_module(mod)

                meta = getattr(mod, "PLUGIN_META", None)
                if not isinstance(meta, dict) or not meta.get("name"):
                    raise ValueError("Missing PLUGIN_META dict with a non-empty 'name'")

                plugin_name = str(meta["name"]).strip()
                if not _NAME_RE.match(plugin_name):
                    raise ValueError(f"Invalid plugin name '{plugin_name}'")

                description = str(meta.get("description", "")).strip()
                is_enabled = plugin_name.lower() not in self.disabled_names

                tools: list[Callable[..., Any]] = []
                if hasattr(mod, "TOOLS") and isinstance(mod.TOOLS, (list, tuple)):
                    candidates = list(mod.TOOLS)
                elif callable(getattr(mod, "run", None)):
                    candidates = [getattr(mod, "run")]
                else:
                    raise ValueError("Plugin must define callable 'run(...)' or 'TOOLS = [...]'")

                for fn in candidates:
                    if not callable(fn):
                        raise ValueError(f"Non-callable entry in TOOLS: {fn!r}")
                    tool_name = getattr(fn, "__name__", "")
                    if tool_name == "run":
                        fn.__name__ = plugin_name
                        tool_name = plugin_name
                    if not _NAME_RE.match(tool_name):
                        raise ValueError(f"Invalid tool function name '{tool_name}'")
                    if tool_name in seen_tool_names:
                        raise ValueError(f"Tool name collision with '{tool_name}'")
                    if not inspect.getdoc(fn) and description:
                        fn.__doc__ = description
                    seen_tool_names.add(tool_name)
                    tools.append(fn)

                self.records.append(
                    PluginRecord(
                        name=plugin_name,
                        description=description,
                        file=file_path.name,
                        enabled=is_enabled,
                        valid=True,
                        tools=tools,
                    )
                )
            except Exception as exc:
                self.records.append(
                    PluginRecord(
                        name=file_path.stem,
                        file=file_path.name,
                        enabled=False,
                        valid=False,
                        error=f"{exc}\n{traceback.format_exc(limit=2)}".strip(),
                    )
                )
        return self.records

    def get_tools(self) -> list[Callable[..., Any]]:
        """Returns active, validated plugin tool callables."""
        active: list[Callable[..., Any]] = []
        for rec in self.records:
            if rec.valid and rec.enabled:
                active.extend(rec.tools)
        return active

    def list_plugins(self) -> list[dict[str, Any]]:
        """Returns JSON-serializable plugin metadata for API status endpoints."""
        return [
            {
                "name": rec.name,
                "description": rec.description,
                "file": rec.file,
                "enabled": rec.enabled,
                "valid": rec.valid,
                "error": rec.error,
                "tools": [getattr(fn, "__name__", "") for fn in rec.tools],
            }
            for rec in self.records
        ]
