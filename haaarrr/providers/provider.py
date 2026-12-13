"""provider.py: the contract every model provider implements.   [GIVEN, complete]

A provider turns (system prompt + history + tools) into a STREAM of events.
Streaming matters: users want to see text as it's generated, and long
responses can hit HTTP timeouts if you wait for the whole thing.

The final event of every successful stream is `message_done`, which carries
the fully-assembled assistant Message. The loop only needs that one; the
deltas are for the UI.

Stream events are plain dicts with a "type" key:
    {"type": "text_delta", "text": str}
    {"type": "thinking_delta", "text": str}
    {"type": "tool_call_start", "id": str, "name": str}
    {"type": "tool_call_delta", "id": str, "partial_json": str}
    {"type": "message_done", "message": Message, "stop_reason": StopReason, "usage": Usage}
    {"type": "error", "error": str}
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from haaarrr.types import JSONSchema, Message

StreamEvent = dict[str, Any]


@dataclass
class ToolSpec:
    """What the model sees about a tool: name, description, input schema."""

    name: str
    description: str
    input_schema: JSONSchema


@dataclass
class ProviderRequest:
    model: str
    system: str
    messages: list[Message]
    tools: list[ToolSpec]
    max_tokens: int
    # Reasoning effort hint ("low" | "medium" | "high" | "xhigh" | "max"). Providers may ignore it.
    effort: str | None = None
    # Set this asyncio.Event to abort (Ctrl-C). Providers should stop streaming when it is set.
    signal: asyncio.Event | None = field(default=None)


class Provider(Protocol):
    name: str

    def stream(self, req: ProviderRequest) -> AsyncIterator[StreamEvent]: ...


async def complete(provider: Provider, req: ProviderRequest) -> StreamEvent:
    """Drain a stream and return the final `message_done` event. Useful for
    non-interactive calls such as compaction summaries. [GIVEN]"""
    async for ev in provider.stream(req):
        if ev["type"] == "error":
            raise RuntimeError(ev["error"])
        if ev["type"] == "message_done":
            return ev
    raise RuntimeError("Provider stream ended without message_done")
