"""sse.py: parse a Server-Sent Events (text/event-stream) body.   [YOU: 1.2a]

OpenRouter, OpenAI and Anthropic all stream responses as SSE. The wire format:

    event: content_block_delta\n        <- optional (OpenRouter doesn't send it)
    data: {"type":"content_block_delta",...}\n
    \n                                   <- a blank line ends one event

    : OPENROUTER PROCESSING\n           <- a comment (keep-alive): ignore it
    data: line one\n
    data: line two\n                     <- multiple data lines are joined with "\n"
    \n

READ: developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
      (section "Event stream format")
"""

from __future__ import annotations

import codecs
from collections.abc import AsyncGenerator, AsyncIterable
from dataclasses import dataclass


@dataclass
class SSEEvent:
    # All `data:` lines of this event joined with "\n".
    data: str
    # Value of the `event:` field, if any.
    event: str | None = None


# TODO(1.2a): Implement parse_sse.
#
# HINT: The network hands you arbitrary CHUNKS of bytes. A chunk can end in the
#       middle of a line, or even in the middle of a multi-byte UTF-8 character.
#       So: keep a string `buffer`, append each decoded chunk, and only process
#       COMPLETE lines (everything up to the last "\n"). Keep the rest buffered.
# HINT: Decode with ONE incremental decoder:
#           decoder = codecs.getincrementaldecoder("utf-8")()
#           text = decoder.decode(chunk)           # holds back half-characters
#       and call decoder.decode(b"", final=True) at the end. (Decoding each chunk
#       with chunk.decode() would crash on a split character: try it!)
# HINT: Lines may end in "\r\n". Strip a trailing "\r".
# HINT: Per line:
#         ""               -> dispatch the current event (if it has data), then reset
#         starts with ":"  -> comment, skip
#         "field: value"   -> split on the FIRST ":" (line.partition(":")); drop ONE
#                             leading space from value
#         field "event"    -> remember event name
#         field "data"     -> append value to a data-lines list
# HINT: When the stream ends, dispatch any final event that wasn't followed by a blank line.
# GOTCHA: An event with no data lines is not dispatched.
# GOTCHA: This is an async generator: `async for chunk in body:` ... `yield SSEEvent(...)`.
#
# TEST: pytest tests/test_sse.py
async def parse_sse(body: AsyncIterable[bytes]) -> AsyncGenerator[SSEEvent, None]:
    decoder = codecs.getincrementaldecoder("utf-8")()
    buffer = ""
    data_lines: list[str] = []
    event_name: str | None = None

    def handle(line: str) -> SSEEvent | None:
        nonlocal data_lines, event_name
        if line == "":
            if not data_lines:
                event_name = None
                return None
            event = SSEEvent(data="\n".join(data_lines), event=event_name)
            data_lines = []
            event_name = None
            return event
        if line.startswith(":"):
            return None
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event_name = value
        elif field == "data":
            data_lines.append(value)
        return None

    async for chunk in body:
        buffer += decoder.decode(chunk)
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            event = handle(line.removesuffix("\r"))
            if event is not None:
                yield event

    buffer += decoder.decode(b"", final=True)
    if buffer:
        event = handle(buffer.removesuffix("\r"))
        if event is not None:
            yield event
    event = handle("")
    if event is not None:
        yield event
