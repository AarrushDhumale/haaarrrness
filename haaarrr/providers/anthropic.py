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

from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any

import httpx

from haaarrr.providers.provider import ProviderRequest, StreamEvent, ToolSpec
from haaarrr.providers.sse import SSEEvent, parse_sse
from haaarrr.types import Message

ANTHROPIC_VERSION = "2023-06-01"

# ── 3.3a: request building ───────────────────────────────────────────────────


# TODO(3.3a): Convert our ToolSpecs to Anthropic tool definitions.
# HINT: Anthropic wants { name, description, input_schema } (snake_case, same as ours).
# HINT: Also set `"eager_input_streaming": True` on each tool. It makes large tool
#       inputs (like a whole file for write_file) stream as they're generated
#       instead of arriving in one burst. The price: YOU must handle input JSON
#       that fails to parse (see 3.3b GOTCHA below).
def to_anthropic_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    raise NotImplementedError("TODO(3.3a): to_anthropic_tools")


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
    raise NotImplementedError("TODO(3.3a): to_anthropic_messages")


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
    raise NotImplementedError("TODO(3.3a): build_request_body")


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
    raise NotImplementedError("TODO(3.3b): events_from_anthropic_stream")
    yield  # pragma: no cover  (delete this unreachable `yield` when you implement)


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
        raise NotImplementedError("TODO(3.3c): AnthropicProvider.stream")
        yield  # pragma: no cover  (delete this unreachable `yield` when you implement)
