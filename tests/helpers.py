"""Shared test helpers. [GIVEN] You don't need to change anything here."""

from __future__ import annotations

import copy
import os
import tempfile
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import httpx

from haaarrr.providers.provider import ProviderRequest, StreamEvent
from haaarrr.providers.sse import SSEEvent
from haaarrr.types import Message, StopReason, Usage

FIXTURES = Path(__file__).parent / "fixtures"

T = TypeVar("T")


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


async def stream_of(data: str | bytes, chunk_size: int = 1 << 30) -> AsyncIterator[bytes]:
    """An async byte stream that delivers `data` in chunks of `chunk_size` bytes."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    for i in range(0, len(raw), chunk_size):
        yield raw[i : i + chunk_size]


async def fixture_events(text: str) -> AsyncGenerator[SSEEvent, None]:
    """A deliberately simple SSE splitter for WHOLE, well-formed fixture files.

    It lets the provider tests run without depending on YOUR parse_sse (1.2a).
    (It doesn't handle chunking, comments or CRLF: that's your job in sse.py.)
    """
    for raw in text.split("\n\n"):
        event: str | None = None
        data: list[str] = []
        for line in raw.split("\n"):
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data.append(line[6:])
        if data:
            yield SSEEvent(data="\n".join(data), event=event)


async def collect(it: Any) -> list[Any]:
    return [x async for x in it]


def temp_dir(prefix: str = "haaarrr-test-") -> str:
    return os.path.realpath(tempfile.mkdtemp(prefix=prefix))


def mock_client(
    status: int,
    body: str,
    seen: dict[str, Any],
    chunk_size: int = 13,
) -> httpx.AsyncClient:
    """An httpx client that returns a canned response and records the request in `seen`."""

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["method"] = request.method
        seen["headers"] = request.headers
        seen["body"] = request.content.decode("utf-8")
        if status == 200:
            return httpx.Response(status, content=stream_of(body, chunk_size))
        return httpx.Response(status, content=body.encode("utf-8"))

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


ZERO_USAGE = Usage(input_tokens=0, output_tokens=0)


@dataclass
class Scripted:
    """One scripted model reply for FakeProvider."""

    message: Message | None = None
    stop_reason: StopReason | None = None
    usage: Usage | None = None
    # If set, the stream yields this error instead of message_done.
    error: str | None = None
    # Called when this reply is requested (e.g. to abort mid-turn).
    on_request: Callable[[ProviderRequest], None] | None = None


class FakeProvider:
    """A Provider that replays scripted replies and records every request."""

    name = "fake"

    def __init__(self, replies: list[Scripted]) -> None:
        self.replies = replies
        self.requests: list[ProviderRequest] = []

    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        # Snapshot the messages: the loop keeps mutating the same history list.
        snapshot = copy.copy(req)
        snapshot.messages = copy.deepcopy(req.messages)
        self.requests.append(snapshot)
        if not self.replies:
            raise RuntimeError("FakeProvider: no more scripted replies")
        r = self.replies.pop(0)
        if r.on_request:
            r.on_request(req)
        if r.error:
            yield {"type": "error", "error": r.error}
            return
        assert r.message is not None
        message = r.message
        for b in message["content"]:
            if b["type"] == "text":
                yield {"type": "text_delta", "text": b["text"]}
        has_tools = any(b["type"] == "tool_use" for b in message["content"])
        yield {
            "type": "message_done",
            "message": message,
            "stop_reason": r.stop_reason or ("tool_use" if has_tools else "end_turn"),
            "usage": r.usage or Usage(input_tokens=10, output_tokens=5),
        }


class EchoProvider:
    """A Provider whose reply is computed from the request by `fn(req) -> text`. [GIVEN]

    Unlike FakeProvider (a fixed script), this is safe when calls run concurrently,
    because each reply depends only on its own request.
    """

    name = "echo"

    def __init__(self, fn: Callable[[ProviderRequest], str]) -> None:
        self.fn = fn
        self.requests: list[ProviderRequest] = []

    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        self.requests.append(req)
        out = self.fn(req)
        msg: Message = {"role": "assistant", "content": [{"type": "text", "text": out}]}
        yield {"type": "text_delta", "text": out}
        yield {"type": "message_done", "message": msg, "stop_reason": "end_turn", "usage": Usage(input_tokens=10, output_tokens=5)}


def reply(text: str, usage: Usage | None = None) -> Scripted:
    """Shorthand for a plain-text scripted reply. [GIVEN]"""
    return Scripted(message={"role": "assistant", "content": [{"type": "text", "text": text}]}, usage=usage)
