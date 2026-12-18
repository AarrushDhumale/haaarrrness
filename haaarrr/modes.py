"""modes.py: code mode vs chat mode.   [YOU: 5.1]

Same engine, two personalities:
  code  the default. Full tool set, terse, verifies its work.
  chat  conversation, explanation, writing and text extraction. Can look at
        files (read-only tools) but can never change anything or run commands.

Why a mode instead of "just ask nicely"? A prompt can be ignored; a missing
tool cannot. Chat mode is safe by construction.
"""

from __future__ import annotations

from typing import Literal

from haaarrr.agent.system_prompt import BASE_PROMPT
from haaarrr.tools.tool import ToolRegistry

Mode = Literal["code", "chat"]
MODES: tuple[Mode, ...] = ("code", "chat")

CHAT_PROMPT = """You are haaarrr in chat mode, a thoughtful conversation partner.
Answer clearly and in plain language. Ask a short clarifying question when the request is ambiguous.
You may read files the user points you to, but you cannot edit files or run commands in this mode.
When explaining something technical, define terms before using them and prefer one concrete example.
"""


# TODO(5.1a): Pick the base prompt for a mode.
# HINT: "chat" -> CHAT_PROMPT, anything else -> BASE_PROMPT.
# HINT: build_system_prompt (1.4b) takes it through PromptEnv(base=...).
def mode_prompt(mode: Mode) -> str:
    return CHAT_PROMPT if mode == "chat" else BASE_PROMPT


# TODO(5.1b): Narrow the tool set for a mode.
# HINT: code -> return the registry unchanged. chat -> a NEW ToolRegistry holding only
#       tools whose `read_only` attribute is True. Never mutate the input registry.
# HINT: Iterate registry.names() and registry.get(name).
def tools_for_mode(mode: Mode, registry: ToolRegistry) -> ToolRegistry:
    if mode != "chat":
        return registry
    filtered = ToolRegistry()
    for name in registry.names():
        tool = registry.get(name)
        if tool is not None and getattr(tool, "read_only", False):
            filtered.register(tool)
    return filtered
