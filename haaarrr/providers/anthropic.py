"""anthropic.py: talk to the Claude Messages API over plain HTTP.   [YOU: 3.3, optional]

OPTIONAL (stage 3.3). Your main provider is OpenRouter (openrouter.py). This
adapter speaks Anthropic's NATIVE Messages format instead, which exposes
Claude-specific features (signed thinking blocks, fine-grained cache
breakpoints, eager tool-input streaming). Comparing the two formats is the
lesson. You can use it two ways:
  - via OpenRouter, which also serves this format: base_url "https://openrouter.ai/api"
    and auth_token = your OpenRouter key (-> POST https://openrouter.ai/api/v1/messages)
  - directly against api.anthropic.com with an Anthropic API key.

We use raw HTTP on purpose so you SEE the wire format. In a production tool
you'd likely use the official SDK (the `anthropic` package), which does all of
this for you. Once yours works, compare it with how pi-mono's `pi-ai`
package and opencode handle the same stream.

The flow:  ProviderRequest --build_request_body--> JSON body --httpx--> SSE
           --parse_sse--> SSEEvent --events_from_anthropic_stream--> StreamEvent

READ: docs.claude.com/en/api/messages            (request body)
      docs.claude.com/en/docs/build-with-claude/streaming   (event types: read it ALL)
      docs.claude.com/en/docs/agents-and-tools/tool-use/overview
LOOK: tests/fixtures/anthropic-*.sse: real-shaped streams. Read them before coding.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any

import httpx

from haaarrr.providers.provider import ProviderRequest, StreamEvent, ToolSpec
from haaarrr.providers.sse import SSEEvent, parse_sse
from haaarrr.types import Message, Usage

ANTHROPIC_VERSION = "2023-06-01"

# ── 3.3a: request building ───────────────────────────────────────────────────


# TODO(3.3a): Convert our ToolSpecs to Anthropic tool definitions.
# HINT: Anthropic wants { name, description, input_schema } (snake_case, same as ours).
# HINT: Also set `"eager_input_streaming": True` on each tool. It makes large tool
#       inputs (like a whole file for write_file) stream as they're generated
#       instead of arriving in one burst. The price: YOU must handle input JSON
#       that fails to parse (see 3.3b GOTCHA below).
def to_anthropic_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.input_schema,
            "eager_input_streaming": True,
        }
        for spec in tools
    ]


# TODO(3.3a): Convert our internal Messages to Anthropic's `messages` list.
# HINT: Our format was designed to mirror Anthropic's, so this is mostly a copy.
#       Map each block by its "type" and build a fresh dict.
# HINT: Only include optional fields (`signature`, `is_error`) when they're set:
#       don't send `"is_error": None`.
# GOTCHA: thinking blocks MUST round-trip unchanged (same `thinking` text, same
#         `signature`). Dropping or editing them breaks the model's reasoning chain.
# GOTCHA: Send only {type, thinking, signature}: never our OpenRouter-only `details`.
#         Drop thinking blocks that have no signature (they came from another provider).
def to_anthropic_messages(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for message in messages:
        content: list[dict[str, Any]] = []
        for block in message["content"]:
            if block["type"] == "text":
                content.append({"type": "text", "text": block["text"]})
            elif block["type"] == "thinking":
                signature = block.get("signature")
                if not signature:
                    continue
                content.append({"type": "thinking", "thinking": block["thinking"], "signature": signature})
            elif block["type"] == "tool_use":
                content.append(
                    {
                        "type": "tool_use",
                        "id": block["id"],
                        "name": block["name"],
                        "input": block["input"],
                    }
                )
            elif block["type"] == "tool_result":
                result: dict[str, Any] = {
                    "type": "tool_result",
                    "tool_use_id": block["tool_use_id"],
                    "content": block["content"],
                }
                is_error = block.get("is_error")
                if is_error is not None:
                    result["is_error"] = is_error
                content.append(result)
            elif block["type"] == "image":
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": block["media_type"],
                            "data": block["data"],
                        },
                    }
                )
        if content:
            out.append({"role": message["role"], "content": content})
    return out


# TODO(3.3a): Build the JSON body for POST /v1/messages.
# HINT: Fields: model, max_tokens, stream: True, system (a string is fine for now),
#       messages, tools, thinking: {"type": "adaptive"},
#       output_config: {"effort": effort} (only if req.effort is set).
# HINT: Omit `tools` entirely when there are none.
#
# TODO(3.3d): Prompt caching. Without it you re-pay for the whole history every
#            turn. With it, repeated prefixes cost ~10%.
# HINT: Send `system` as a list: [{"type": "text", "text": ..., "cache_control": {"type": "ephemeral"}}].
# HINT: Also put cache_control on the LAST content block of the LAST message.
#       The cache is a PREFIX match (tools -> system -> messages): marking the end
#       of history means next turn's request reuses everything up to here.
# GOTCHA: Don't mutate req.messages: copy the block you add cache_control to.
#         (to_anthropic_messages already builds fresh dicts, so mutate ITS output.)
# READ: docs.claude.com/en/docs/build-with-claude/prompt-caching
# TEST: pytest -k "3.3d"
def build_request_body(req: ProviderRequest) -> dict[str, Any]:
    messages = to_anthropic_messages(req.messages)
    if messages and messages[-1]["content"]:
        last_blocks = messages[-1]["content"]
        last_blocks[-1] = {**last_blocks[-1], "cache_control": {"type": "ephemeral"}}

    body: dict[str, Any] = {
        "model": req.model,
        "max_tokens": req.max_tokens,
        "stream": True,
        "system": [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}],
        "messages": messages,
        "thinking": {"type": "adaptive"},
    }
    if req.tools:
        body["tools"] = to_anthropic_tools(req.tools)
    if req.effort:
        body["output_config"] = {"effort": req.effort}
    return body


# ── 3.3b: response stream -> our StreamEvents ────────────────────────────────


# TODO(3.3b): Turn Anthropic SSE events into our StreamEvents, and assemble the
#             final Message.
#
# The event sequence (see the fixtures!):
#   message_start          -> message.usage has input_tokens (+ cache_* tokens)
#   content_block_start    -> { index, content_block: {type: "text"|"thinking"|"tool_use", ...} }
#   content_block_delta    -> { index, delta: {type: "text_delta", text}
#                                            | {type: "thinking_delta", thinking}
#                                            | {type: "signature_delta", signature}
#                                            | {type: "input_json_delta", partial_json} }
#   content_block_stop     -> { index }  <- tool_use input JSON is complete now: parse it
#   message_delta          -> { delta: { stop_reason }, usage: { output_tokens } }
#   message_stop           -> done: yield message_done
#   ping                   -> ignore
#   error                  -> { error: { type, message } } -> yield {"type": "error", ...}
#
# HINT: Keep a dict of in-progress blocks keyed by `index`. For tool_use
#       blocks also keep a string buffer of partial_json per index.
# HINT: Yield as you go: text_delta / thinking_delta / tool_call_start /
#       tool_call_delta. Yield message_done once, at message_stop.
# HINT: Map stop reasons: end_turn | tool_use | max_tokens | refusal pass
#       through; anything else (stop_sequence, pause_turn, ...) -> "end_turn".
# HINT: Usage (from message_start): cache_read_tokens <- cache_read_input_tokens,
#       cache_write_tokens <- cache_creation_input_tokens (only when present).
#       input_tokens <- input_tokens + cache read + cache write: Anthropic's
#       input_tokens counts only the UNcached part, but our Usage means "all".
#       output_tokens <- message_delta usage.output_tokens (cumulative: take the latest).
# HINT: Skip block types you don't know (e.g. "redacted_thinking", server tools)
#       rather than crashing.
# GOTCHA: A tool with NO arguments streams an empty partial_json (""): parse
#         "" as {}.
# GOTCHA: With eager_input_streaming the JSON can be invalid/truncated. Don't
#         raise: set input to {"_parse_error": "<message>", "_raw": "<the json>"}.
#         The loop (1.3) turns that into an error tool_result the model can fix.
# GOTCHA: `data` is a JSON string: json.loads it. Use `ev.event` or the parsed
#         `type` field, they match.
#
# TEST: pytest tests/test_anthropic.py
async def events_from_anthropic_stream(events: AsyncIterable[SSEEvent]) -> AsyncGenerator[StreamEvent, None]:
    blocks: dict[int, dict[str, Any]] = {}
    tool_buffers: dict[int, list[str]] = {}
    usage = Usage()
    stop_reason = "end_turn"
    done = False

    def map_stop(reason: str | None) -> str:
        if reason in ("end_turn", "tool_use", "max_tokens", "refusal"):
            return reason
        return "end_turn"

    def final_message() -> dict[str, Any]:
        content = [blocks[index] for index in sorted(blocks)]
        return {"role": "assistant", "content": content}

    async for event in events:
        try:
            data = json.loads(event.data)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        kind = data.get("type") or event.event

        if kind == "error":
            error = data.get("error")
            if isinstance(error, dict):
                err_type = error.get("type")
                error_message = str(error.get("message") or error)
                if err_type:
                    error_message = f"{err_type}: {error_message}"
            else:
                error_message = str(error)
            yield {"type": "error", "error": error_message}
            return

        if kind == "message_start":
            start_message = data.get("message") or {}
            start_usage = start_message.get("usage") or {}
            cache_read = start_usage.get("cache_read_input_tokens")
            cache_write = start_usage.get("cache_creation_input_tokens")
            uncached = int(start_usage.get("input_tokens") or 0)
            usage.input_tokens = uncached + int(cache_read or 0) + int(cache_write or 0)
            usage.output_tokens = int(start_usage.get("output_tokens") or 0)
            if cache_read is not None:
                usage.cache_read_tokens = int(cache_read)
            if cache_write is not None:
                usage.cache_write_tokens = int(cache_write)
            continue

        if kind == "content_block_start":
            index = int(data.get("index") or 0)
            content_block = data.get("content_block") or {}
            block_type = content_block.get("type")
            if block_type == "text":
                blocks[index] = {"type": "text", "text": str(content_block.get("text") or "")}
            elif block_type == "thinking":
                blocks[index] = {
                    "type": "thinking",
                    "thinking": str(content_block.get("thinking") or ""),
                    "signature": str(content_block.get("signature") or ""),
                }
            elif block_type == "tool_use":
                tool_id = str(content_block.get("id") or "")
                tool_name = str(content_block.get("name") or "")
                blocks[index] = {"type": "tool_use", "id": tool_id, "name": tool_name, "input": {}}
                tool_buffers[index] = []
                yield {"type": "tool_call_start", "id": tool_id, "name": tool_name}
            continue

        if kind == "content_block_delta":
            index = int(data.get("index") or 0)
            block = blocks.get(index)
            if block is None:
                continue
            delta = data.get("delta") or {}
            delta_type = delta.get("type")
            if delta_type == "text_delta" and block["type"] == "text":
                piece = str(delta.get("text") or "")
                if piece:
                    block["text"] += piece
                    yield {"type": "text_delta", "text": piece}
            elif delta_type == "thinking_delta" and block["type"] == "thinking":
                piece = str(delta.get("thinking") or "")
                if piece:
                    block["thinking"] += piece
                    yield {"type": "thinking_delta", "text": piece}
            elif delta_type == "signature_delta" and block["type"] == "thinking":
                block["signature"] += str(delta.get("signature") or "")
            elif delta_type == "input_json_delta" and block["type"] == "tool_use":
                piece = str(delta.get("partial_json") or "")
                tool_buffers.setdefault(index, []).append(piece)
                if piece:
                    yield {"type": "tool_call_delta", "id": block["id"], "partial_json": piece}
            continue

        if kind == "content_block_stop":
            index = int(data.get("index") or 0)
            block = blocks.get(index)
            if block is not None and block["type"] == "tool_use":
                raw = "".join(tool_buffers.get(index, []))
                if raw.strip():
                    try:
                        parsed = json.loads(raw)
                        if isinstance(parsed, dict):
                            block["input"] = parsed
                        else:
                            block["input"] = {"_parse_error": "Expected a JSON object", "_raw": raw}
                    except json.JSONDecodeError as e:
                        block["input"] = {"_parse_error": str(e), "_raw": raw}
                else:
                    block["input"] = {}
            continue

        if kind == "message_delta":
            delta = data.get("delta") or {}
            raw_stop = delta.get("stop_reason")
            if raw_stop is not None:
                stop_reason = map_stop(str(raw_stop))
            delta_usage = data.get("usage") or {}
            if "output_tokens" in delta_usage:
                usage.output_tokens = int(delta_usage.get("output_tokens") or 0)
            continue

        if kind == "message_stop":
            yield {
                "type": "message_done",
                "message": final_message(),
                "stop_reason": stop_reason,
                "usage": usage,
            }
            done = True
            return

    if not done:
        yield {
            "type": "message_done",
            "message": final_message(),
            "stop_reason": stop_reason,
            "usage": usage,
        }


# ── 3.3c: the provider ───────────────────────────────────────────────────────


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str | None = None,
        auth_token: str | None = None,
        base_url: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.auth_token = auth_token
        self.base_url = base_url or "https://api.anthropic.com"
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=15.0))

    # TODO(3.3c): POST the body and stream events back.
    # HINT: URL: f"{self.base_url}/v1/messages"
    # HINT: Headers: "content-type": "application/json",
    #                "anthropic-version": ANTHROPIC_VERSION,
    #                and EITHER "x-api-key": api_key  OR  "authorization": f"Bearer {auth_token}".
    # HINT: Same structure as OpenRouterProvider.stream (1.2d): client.stream(...),
    #       non-200 -> one error event with status + body, otherwise
    #       events_from_anthropic_stream(parse_sse(res.aiter_bytes())).
    # HINT: Wrap in try/except httpx.HTTPError and yield an error event on network failure.
    #       If req.signal is set, yield {"type": "error", "error": "aborted"}.
    # LATER: retry 429 / 529 with exponential backoff, honoring `retry-after`.
    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        if req.signal is not None and req.signal.is_set():
            yield {"type": "error", "error": "aborted"}
            return

        url = f"{self.base_url.rstrip('/')}/v1/messages"
        headers = {
            "content-type": "application/json",
            "anthropic-version": ANTHROPIC_VERSION,
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        elif self.auth_token:
            headers["authorization"] = f"Bearer {self.auth_token}"

        try:
            async with self.client.stream("POST", url, json=build_request_body(req), headers=headers) as response:
                if response.status_code != 200:
                    await response.aread()
                    yield {"type": "error", "error": f"{response.status_code}: {response.text}"}
                    return
                async for event in events_from_anthropic_stream(parse_sse(response.aiter_bytes())):
                    if req.signal is not None and req.signal.is_set():
                        yield {"type": "error", "error": "aborted"}
                        return
                    yield event
        except (httpx.HTTPError, OSError) as e:
            yield {"type": "error", "error": str(e)}
