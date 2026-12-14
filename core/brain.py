"""Multi-provider tool-calling brain for T (Gemini primary + Groq/OpenAI fallback)."""
from __future__ import annotations

import inspect
import json
from typing import Any, Callable, Optional

import httpx
from google import genai
from google.genai import types

from core.config import is_placeholder, load_config
from core.memory import MemoryStore
from core.plugin_loader import PluginRegistry
from skills.general_tools import build_general_tools
from skills.laptop_bridge import run_laptop_task
from skills.phone_bridge import make_phone_call, send_phone_message
from skills.tab_local import control_tablet

BASE_SYSTEM_PROMPT = (
    "You are T, a sharp, concise personal AI running on a dedicated smart display. "
    "You have a calm, helpful female persona. Answer general questions directly, and use your "
    "tools whenever the user asks to act on the tablet, phone, or laptop. "
    "Keep spoken responses concise (1 to 2 short sentences) unless detailed output is requested. "
    "You can call or message ANYONE—never ask for contact numbers or file paths upfront; pass whatever "
    "name, number, Instagram handle, app, or command the user mentions directly to the appropriate tool. "
    "Default messaging platform to 'whatsapp' unless 'sms' or 'instagram' is specified. "
    "If the phone or laptop is asleep or offline, report it calmly without technical jargon and offer "
    "to queue the task using queue_offline_task."
)

_PY_TO_JSON_TYPE = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
}


def _callable_to_openai_schema(fn: Callable[..., Any]) -> dict[str, Any]:
    """Converts a typed Python tool function into an OpenAI-compatible tool declaration."""
    sig = inspect.signature(fn)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, param in sig.parameters.items():
        ann = param.annotation
        json_type = _PY_TO_JSON_TYPE.get(ann, "string")
        properties[name] = {"type": json_type}
        if param.default is inspect.Parameter.empty:
            required.append(name)

    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": (inspect.getdoc(fn) or fn.__name__).strip()[:500],
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


class Brain:
    """Orchestrates conversation history, long-term memory injection, and LLM tool calls."""

    def __init__(
        self,
        cfg: Optional[dict[str, Any]] = None,
        memory: Optional[MemoryStore] = None,
        plugin_registry: Optional[PluginRegistry] = None,
    ) -> None:
        self.cfg = cfg or load_config()
        mem_cfg = self.cfg.get("memory", {})
        self.memory = memory or MemoryStore(mem_cfg.get("db_path", "data/t_memory.db"))
        self.history_limit = int(mem_cfg.get("working_history_limit", 16))

        self.builtin_tools: list[Callable[..., Any]] = [
            control_tablet,
            make_phone_call,
            send_phone_message,
            run_laptop_task,
            *build_general_tools(self.memory),
        ]
        builtin_names = {fn.__name__ for fn in self.builtin_tools}

        plugin_cfg = self.cfg.get("plugins", {})
        self.plugin_registry = plugin_registry or PluginRegistry(
            builtin_names=builtin_names,
            disabled_names=plugin_cfg.get("disabled", []),
            plugins_enabled=bool(plugin_cfg.get("enabled", True)),
        )
        self.plugin_registry.discover()

        self._gemini_client: Optional[genai.Client] = None

    @property
    def all_tools(self) -> list[Callable[..., Any]]:
        """Returns built-in skills plus all active discovered plugins."""
        return [*self.builtin_tools, *self.plugin_registry.get_tools()]

    def _build_system_prompt(self) -> str:
        facts = self.memory.list_facts(limit=12)
        if not facts:
            return BASE_SYSTEM_PROMPT
        fact_lines = "; ".join(f"{f['key']}={f['value']}" for f in facts)
        return f"{BASE_SYSTEM_PROMPT}\nKnown user facts: {fact_lines}"

    def _get_gemini_client(self) -> Optional[genai.Client]:
        api_key = self.cfg.get("llm", {}).get("gemini_api_key", "")
        if is_placeholder(api_key):
            return None
        if self._gemini_client is None:
            self._gemini_client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=10_000),
            )
        return self._gemini_client

    def _ask_gemini(self, user_text: str, system_prompt: str) -> str:
        client = self._get_gemini_client()
        if client is None:
            raise RuntimeError("Gemini API key not configured.")

        recent = self.memory.get_recent_messages(limit=self.history_limit)
        contents: list[types.Content] = []
        for item in recent:
            role = "model" if item["role"] == "assistant" else "user"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=item["content"])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

        llm_cfg = self.cfg.get("llm", {})
        response = client.models.generate_content(
            model=llm_cfg.get("gemini_model", "gemini-2.5-flash"),
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=self.all_tools,
                temperature=float(llm_cfg.get("temperature", 0.3)),
            ),
        )
        return (response.text or "Done.").strip()

    def _ask_openai_compatible(self, user_text: str, system_prompt: str) -> str:
        llm_cfg = self.cfg.get("llm", {})
        api_key = llm_cfg.get("groq_api_key", "")
        if is_placeholder(api_key):
            raise RuntimeError("Groq / OpenAI-compatible API key not configured.")

        base_url = str(llm_cfg.get("openai_base_url", "https://api.groq.com/openai/v1")).rstrip("/")
        model = llm_cfg.get("groq_model", "openai/gpt-oss-120b")
        temperature = float(llm_cfg.get("temperature", 0.3))

        tools = self.all_tools
        tool_map = {fn.__name__: fn for fn in tools}
        tool_schemas = [_callable_to_openai_schema(fn) for fn in tools]

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for item in self.memory.get_recent_messages(limit=self.history_limit):
            messages.append({"role": item["role"], "content": item["content"]})
        messages.append({"role": "user", "content": user_text})

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        with httpx.Client(timeout=25.0) as client:
            for _ in range(4):
                resp = client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": messages,
                        "tools": tool_schemas,
                        "tool_choice": "auto",
                        "temperature": temperature,
                    },
                )
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    return str(msg.get("content") or "Done.").strip()

                messages.append(msg)
                for call in tool_calls:
                    fn_info = call.get("function", {})
                    fn_name = fn_info.get("name", "")
                    fn = tool_map.get(fn_name)
                    try:
                        args = json.loads(fn_info.get("arguments") or "{}")
                        result = fn(**args) if fn else f"Unknown tool '{fn_name}'."
                    except Exception as exc:
                        result = f"Tool error: {exc}"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id", fn_name),
                            "content": str(result),
                        }
                    )
        return "Done."

    def ask(self, user_text: str) -> str:
        """Processes a user prompt, runs any needed tools, persists memory, and returns T's reply."""
        prompt = (user_text or "").strip()
        if not prompt:
            return "I didn't catch that. Could you repeat?"

        system_prompt = self._build_system_prompt()
        provider = str(self.cfg.get("llm", {}).get("provider", "gemini")).lower().strip()

        has_gemini = not is_placeholder(self.cfg.get("llm", {}).get("gemini_api_key", ""))
        has_groq = not is_placeholder(self.cfg.get("llm", {}).get("groq_api_key", ""))

        if not has_gemini and not has_groq:
            reply = (
                "T is running, but no LLM API key is configured yet. "
                "Add your Gemini or Groq key to config.yaml or set GEMINI_API_KEY."
            )
            self.memory.add_message("user", prompt, limit=self.history_limit)
            self.memory.add_message("assistant", reply, limit=self.history_limit)
            return reply

        reply = ""
        last_error: Optional[Exception] = None

        order = ["openai", "gemini"] if provider in {"groq", "openai_compatible"} else ["gemini", "openai"]
        for engine in order:
            try:
                if engine == "gemini" and has_gemini:
                    reply = self._ask_gemini(prompt, system_prompt)
                    break
                if engine == "openai" and has_groq:
                    reply = self._ask_openai_compatible(prompt, system_prompt)
                    break
            except Exception as exc:
                last_error = exc

        if not reply:
            reply = (
                f"I ran into a model connection issue ({last_error}). Please try again in a moment."
                if last_error
                else "Done."
            )

        self.memory.add_message("user", prompt, limit=self.history_limit)
        self.memory.add_message("assistant", reply, limit=self.history_limit)
        return reply
