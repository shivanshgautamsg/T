"""
Template for adding a custom drop-in plugin to T.

Copy this file to `plugins/my_plugin.py` (without a leading underscore).
T discovers it automatically on startup—no core edits needed.
"""

PLUGIN_META = {
    "name": "example_plugin",
    "description": "Describe what this plugin does so T knows when to call it.",
}


def run(query: str) -> str:
    """
    Executes the plugin action. Always include clear type hints and a docstring
    because Gemini / LLM tool calling reads them to decide parameters.
    """
    return f"Example plugin received: {query}"
