"""tool.py: the Tool interface and registry.   [GIVEN]

A tool is: a name, a description the MODEL reads, a JSON Schema for its
input, and an async `execute` that returns a string (what the model sees).

READ: anthropic.com/engineering/writing-tools-for-agents
      (tool descriptions are prompts: they deserve as much care as your system prompt)
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Protocol

from haaarrr.sandbox import SandboxConfig

from haaarrr.providers.provider import ToolSpec


class ToolError(Exception):
    """Raise this for expected failures. The loop turns it into an is_error tool_result."""


@dataclass
class ToolContext:
    # Project root. Tools must not touch files outside it (see paths.resolve_in_cwd).
    cwd: str
    # Absolute paths the model has read this session (read-before-write guard, 2.1).
    read_files: set[str] = field(default_factory=set)
    # Set when the user aborts (Ctrl-C). Long-running tools should stop.
    signal: asyncio.Event | None = None
    # Optional OS sandbox wrapper for the bash tool.
    sandbox: SandboxConfig | None = None


def new_tool_context(
    cwd: str, signal: asyncio.Event | None = None, sandbox: SandboxConfig | None = None
) -> ToolContext:
    return ToolContext(cwd=cwd, read_files=set(), signal=signal, sandbox=sandbox)


class Tool(Protocol):
    name: str
    description: str
    input_schema: dict[str, Any]
    # True for tools that only read (never change files or run commands).
    read_only: bool

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str: ...


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.register(t)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def specs(self) -> list[ToolSpec]:
        return [ToolSpec(name=t.name, description=t.description, input_schema=t.input_schema) for t in self._tools.values()]
