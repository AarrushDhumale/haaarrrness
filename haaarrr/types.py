"""types.py: the harness's INTERNAL message format.            [GIVEN, complete]

Every provider adapter translates to/from these types, so the rest of the
harness (loop, tools, sessions, UI) never sees a provider-specific shape.
It deliberately mirrors the Anthropic Messages API content-block model,
because that model (a message = a list of typed blocks) generalises well.

Messages and blocks are plain dicts (TypedDicts), so they are trivially
JSON-serialisable: that's what makes sessions (stage 4) easy.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, NotRequired, TypedDict

Role = Literal["user", "assistant"]


class TextBlock(TypedDict):
    type: Literal["text"]
    text: str


class ThinkingBlock(TypedDict):
    """Model reasoning. On current Claude models the text is often empty, but the
    block MUST still be sent back unchanged on the next request, signature
    included, or the model loses its reasoning context."""

    type: Literal["thinking"]
    thinking: str
    # Anthropic's native format: proof the reasoning is genuine.
    signature: NotRequired[str]
    # OpenRouter's format: the raw `reasoning_details` list, sent back as-is (3.2).
    details: NotRequired[list[Any]]


class ToolUseBlock(TypedDict):
    """The model asking us to run a tool. `id` links it to the matching result."""

    type: Literal["tool_use"]
    id: str
    name: str
    input: dict[str, Any]


class ToolResultBlock(TypedDict):
    """Our answer to a ToolUseBlock. Always sent inside a `user` message."""

    type: Literal["tool_result"]
    tool_use_id: str
    content: str
    is_error: NotRequired[bool]


class ImageBlock(TypedDict):
    """An image attachment. `data` is base64; providers translate to image wire formats."""

    type: Literal["image"]
    media_type: str
    data: str
    path: NotRequired[str]


ContentBlock = TextBlock | ThinkingBlock | ToolUseBlock | ToolResultBlock | ImageBlock


class Message(TypedDict):
    role: Role
    content: list[ContentBlock]


@dataclass
class Usage:
    # ALL prompt tokens for the request, cached ones included.
    input_tokens: int = 0
    output_tokens: int = 0
    # Of input_tokens, how many were read from the prompt cache (cheap).
    cache_read_tokens: int | None = None
    # Of input_tokens, how many were written to the prompt cache (a bit pricier).
    cache_write_tokens: int | None = None
    # What the request cost, in USD (OpenRouter reports this).
    cost_usd: float | None = None


# Why the model (or our loop) stopped.
#   end_turn       model finished talking
#   tool_use       model wants tool results before continuing
#   max_tokens     hit the output cap mid-answer
#   refusal        safety classifier declined (check before reading content!)
#   aborted        the user pressed Ctrl-C / the abort event fired
#   max_iterations our loop's safety cap tripped
#   error          transport / API error
StopReason = Literal["end_turn", "tool_use", "max_tokens", "refusal", "aborted", "max_iterations", "error"]

# A JSON Schema object describing a tool's input. Kept loose on purpose.
JSONSchema = dict[str, Any]


# Small helpers that are handy everywhere. Given, use them freely.
def text(t: str) -> TextBlock:
    return {"type": "text", "text": t}


def user_text(t: str) -> Message:
    return {"role": "user", "content": [text(t)]}


def tool_uses(m: Message) -> list[ToolUseBlock]:
    return [b for b in m["content"] if b["type"] == "tool_use"]


def text_of(m: Message) -> str:
    return "".join(b["text"] for b in m["content"] if b["type"] == "text")
