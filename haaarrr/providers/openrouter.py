"""openrouter.py: talk to OpenRouter over plain HTTP.          [YOU: 1.2, 3.1, 3.2]

OpenRouter is one API key for hundreds of models (Claude, GPT, Gemini, Llama,
DeepSeek, free ones...). It speaks the OpenAI **Chat Completions** format, the
lingua franca of LLM APIs, so this same adapter also works with OpenAI,
Groq, vLLM, LM Studio and Ollama (http://localhost:11434/v1): just change
`base_url`.

We use raw HTTP (httpx) on purpose so you SEE the wire format. Once yours
works, compare it with how pi-mono's `packages/ai` and opencode handle it.

The flow:  ProviderRequest --build_request_body--> JSON body --httpx--> SSE
           --parse_sse--> SSEEvent --events_from_openai_stream--> StreamEvent

The interesting part is the IMPEDANCE MISMATCH with our internal format
(haaarrr/types.py), which uses typed content blocks:
  ours:   system prompt is separate
  theirs: system is messages[0] with role "system"
  ours:   assistant content blocks incl. tool_use { id, name, input: dict }
  theirs: assistant { content: str|None, tool_calls: [{ id, type: "function",
                       function: { name, arguments: "<JSON STRING>" } }] }
  ours:   ONE user message holding [tool_result, tool_result]
  theirs: one { role: "tool", tool_call_id, content } message PER result

READ: openrouter.ai/docs/api/reference/overview        (request/response shapes)
      openrouter.ai/docs/api/reference/streaming       (SSE, comments, errors)
      openrouter.ai/docs/guides/features/tool-calling
      platform.openai.com/docs/guides/function-calling (the streaming section)
LOOK: tests/fixtures/openrouter-*.sse: real-shaped streams. Read them before coding.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any

import httpx

from haaarrr.providers.provider import ProviderRequest, StreamEvent, ToolSpec
from haaarrr.providers.sse import SSEEvent, parse_sse
from haaarrr.types import Message, Usage

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# ── 1.2b: request building ───────────────────────────────────────────────────


# TODO(1.2b): Convert our ToolSpecs to Chat Completions tool definitions:
#   { "type": "function", "function": { "name", "description", "parameters": <input_schema> } }
def to_openai_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.input_schema,
            },
        }
        for spec in tools
    ]


# TODO(1.2b): Convert system + our messages to the Chat Completions `messages` list.
# HINT: Start with {"role": "system", "content": system}.
# HINT: user message -> FIRST one {"role": "tool", "tool_call_id", "content"} per
#       tool_result block, THEN (only if there's any text) one
#       {"role": "user", "content": <all text blocks joined with "\n">}.
#       (Tool results must come right after the assistant message that asked for them.)
# HINT: assistant message -> {"role": "assistant", "content": <joined text, or None if none>}
#       plus `tool_calls` (ONLY if there are tool_use blocks), with
#       "arguments": json.dumps(input, separators=(",", ":")).
#       (The compact separators matter: the tests compare '{"path":"a"}', no spaces.)
# HINT: thinking blocks: skip them for now. In 3.2 you'll send their `details`
#       back as `reasoning_details` on the assistant message.
# GOTCHA: is_error has no equivalent here. Just send the content (our tools
#         already write "Error: ..." into it).
def to_openai_messages(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]

    for message in messages:
        blocks = message["content"]
        texts = [b["text"] for b in blocks if b["type"] == "text"]
        joined = "\n".join(texts)

        if message["role"] == "user":
            # Tool results first: they must follow the assistant message that asked.
            for block in blocks:
                if block["type"] == "tool_result":
                    out.append(
                        {
                            "role": "tool",
                            "tool_call_id": block["tool_use_id"],
                            "content": block["content"],
                        }
                    )
            has_images = any(block["type"] == "image" for block in blocks)
            if has_images:
                parts: list[dict[str, Any]] = []
                for block in blocks:
                    if block["type"] == "text":
                        parts.append({"type": "text", "text": block["text"]})
                    elif block["type"] == "image":
                        parts.append(
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{block['media_type']};base64,{block['data']}"
                                },
                            }
                        )
                if parts:
                    out.append({"role": "user", "content": parts})
            elif joined:
                out.append({"role": "user", "content": joined})
            continue

        calls = [
            {
                "id": block["id"],
                "type": "function",
                "function": {
                    "name": block["name"],
                    "arguments": json.dumps(block["input"], separators=(",", ":")),
                },
            }
            for block in blocks
            if block["type"] == "tool_use"
        ]
        reasoning_details: list[Any] = []
        for block in blocks:
            if block["type"] == "thinking":
                details = block.get("details")
                if details:
                    reasoning_details.extend(details)
        # Image blocks in user messages are handled above.
        if not joined and not calls and not reasoning_details:
            continue
        entry: dict[str, Any] = {"role": "assistant", "content": joined or None}
        if calls:
            entry["tool_calls"] = calls
        if reasoning_details:
            entry["reasoning_details"] = reasoning_details
        out.append(entry)

    return out


# TODO(1.2b): Build the JSON body for POST /chat/completions.
# HINT: { "model", "messages", "max_tokens", "stream": True } plus `tools` (omit the
#       key entirely when there are no tools).
# HINT: You do NOT need `stream_options` or `usage: {"include": True}`: OpenRouter
#       always sends usage in the last chunk (those params are deprecated there).
#
# TODO(3.1): Prompt caching. Without it you re-pay full price for the whole
#            history every turn; cached prefixes cost ~10%.
# HINT: OpenAI, DeepSeek, Gemini etc. cache automatically. Anthropic models need
#       opting in: when req.model starts with "anthropic/", add the top-level
#       field  "cache_control": {"type": "ephemeral"}.  OpenRouter then caches up
#       to the end of the conversation for you.
# HINT: Check it worked: the 2nd turn's usage should show cache_read_tokens > 0
#       (the prompt must be > ~512-4096 tokens depending on the model).
# READ: openrouter.ai/docs/guides/best-practices/prompt-caching
# TEST: pytest -k "3.1"
#
# TODO(3.2): Reasoning. If req.effort is set, add  "reasoning": {"effort": req.effort}.
# TEST: pytest -k "3.2"
def build_request_body(req: ProviderRequest) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": req.model,
        "messages": to_openai_messages(req.system, req.messages),
        "max_tokens": req.max_tokens,
        "stream": True,
    }
    if req.tools:
        body["tools"] = to_openai_tools(req.tools)
    if req.model.startswith("anthropic/"):
        body["cache_control"] = {"type": "ephemeral"}
    if req.effort:
        body["reasoning"] = {"effort": req.effort}
    return body


# ── 1.2c: response stream -> our StreamEvents ────────────────────────────────


# TODO(1.2c): Turn the chunk stream into our StreamEvents, and assemble the
#             final Message.
#
# Each SSE `data` is a JSON "chunk" (json.loads it), except the final literal `[DONE]`:
#   { id, model, provider, choices: [{ index: 0, delta: {...}, finish_reason }], usage? }
#
#   choices[0].delta.content            -> str: yield text_delta (skip "")
#   choices[0].delta.tool_calls[]       -> each item has an `index`. The FIRST chunk
#        for an index carries `id` and `function.name` (yield tool_call_start);
#        every chunk may carry a `function.arguments` FRAGMENT (yield
#        tool_call_delta with it, and append it to that index's buffer).
#   choices[0].finish_reason            -> "stop"->end_turn, "tool_calls"->tool_use,
#        "length"->max_tokens, "content_filter"->refusal, anything else->end_turn
#   usage (in the LAST chunk)           -> see below
#   error (top-level, mid-stream)       -> yield {"type": "error", "error": <message>}
#        and STOP: no message_done. (HTTP status was already 200, so errors that
#        happen during generation arrive like this.)
#
# Our event shapes (see providers/provider.py):
#   {"type": "text_delta", "text": ...}
#   {"type": "tool_call_start", "id": ..., "name": ...}
#   {"type": "tool_call_delta", "id": ..., "partial_json": ...}
#   {"type": "message_done", "message": ..., "stop_reason": ..., "usage": Usage(...)}
#
# HINT: Usage: input_tokens <- prompt_tokens, output_tokens <- completion_tokens,
#       cache_read_tokens <- prompt_tokens_details.cached_tokens,
#       cache_write_tokens <- prompt_tokens_details.cache_write_tokens,
#       cost_usd <- usage.cost. Only set the optional ones when present.
# HINT: Yield message_done ONCE, when you see `[DONE]` (or the stream ends without it).
#       Content order: one text block (if there was any text), then the tool_use
#       blocks in index order.
# GOTCHA: The last chunk repeats finish_reason AND carries usage. Don't emit twice.
# GOTCHA: Some chunks have `choices: []`. Use `.get(...)` and `or` defaults everywhere.
# GOTCHA: A tool with no arguments may stream "" (parse as {}). Unparseable
#         JSON must NOT raise: set input to {"_parse_error": "<message>", "_raw": "<json>"}.
#         The loop (1.3) turns that into an error tool_result the model can fix.
# GOTCHA: OpenRouter sends keep-alive comments (": OPENROUTER PROCESSING").
#         Your parse_sse (1.2a) already drops comments, so you never see them here.
#
# TODO(3.2): Reasoning. Chunks may also carry
#   delta.reasoning            -> a string of reasoning text
#   delta.reasoning_details[]  -> dicts like {"type": "reasoning.text", "text", "signature"?, "index"}
#                                 or {"type": "reasoning.summary", "summary"} or
#                                 {"type": "reasoning.encrypted", "data"}
# HINT: Collect every reasoning_details item, in order, into one list.
# HINT: Display: for each chunk, yield thinking_delta with delta.reasoning if it's
#       a non-empty string; otherwise with the text/summary of its reasoning_details.
# HINT: Put a thinking block FIRST in the final message:
#       {"type": "thinking", "thinking": <all displayed text>, "details": <the list>}
#       (only if there was any reasoning). Then in to_openai_messages, send
#       `reasoning_details: block["details"]` on the assistant message, unchanged.
# WHY: For tool use, the model needs its own reasoning back, untouched, on the
#      next request. Drop it and Claude models lose their train of thought.
# VERIFY: OpenRouter's docs only say the array is "built by concatenating all
#      chunks in order". Print a raw stream once (with effort set) to see exactly
#      what fragments look like for your model.
# READ: openrouter.ai/docs/guides/best-practices/reasoning-tokens
#
# TEST: pytest tests/test_openrouter.py
async def events_from_openai_stream(events: AsyncIterable[SSEEvent]) -> AsyncGenerator[StreamEvent, None]:
    text_parts: list[str] = []
    thinking_parts: list[str] = []
    reasoning_details: list[Any] = []
    tool_buffers: dict[int, dict[str, Any]] = {}
    tool_order: list[int] = []
    finish: str | None = None
    usage_raw: dict[str, Any] = {}

    def stop_reason(name: str | None) -> str:
        return {
            "stop": "end_turn",
            "tool_calls": "tool_use",
            "length": "max_tokens",
            "content_filter": "refusal",
        }.get(name or "", "end_turn")

    async for event in events:
        if event.data.strip() == "[DONE]":
            break
        try:
            chunk = json.loads(event.data)
        except json.JSONDecodeError:
            continue

        if "error" in chunk:
            error = chunk["error"]
            if isinstance(error, dict):
                message = str(error.get("message") or error)
                code = error.get("code")
                if code is not None:
                    message = f"{code}: {message}"
            else:
                message = str(error)
            yield {"type": "error", "error": message}
            return

        if chunk.get("usage"):
            usage_raw = chunk["usage"]

        choices = chunk.get("choices") or []
        if not choices:
            continue
        choice = choices[0]
        delta = choice.get("delta") or {}

        content = delta.get("content")
        if isinstance(content, str) and content:
            text_parts.append(content)
            yield {"type": "text_delta", "text": content}

        reasoning = delta.get("reasoning")
        detail_items = delta.get("reasoning_details")
        if isinstance(reasoning, str) and reasoning:
            thinking_parts.append(reasoning)
            yield {"type": "thinking_delta", "text": reasoning}
        elif isinstance(detail_items, list):
            for item in detail_items:
                if not isinstance(item, dict):
                    continue
                piece = item.get("text")
                if not isinstance(piece, str) or not piece:
                    piece = item.get("summary")
                if isinstance(piece, str) and piece:
                    thinking_parts.append(piece)
                    yield {"type": "thinking_delta", "text": piece}
        if isinstance(detail_items, list):
            reasoning_details.extend(detail_items)

        for call in delta.get("tool_calls") or []:
            index = int(call.get("index") or 0)
            function = call.get("function") or {}
            if index not in tool_buffers:
                tool_buffers[index] = {"id": call.get("id") or "", "name": function.get("name") or "", "args": []}
                tool_order.append(index)
                yield {"type": "tool_call_start", "id": tool_buffers[index]["id"], "name": tool_buffers[index]["name"]}
            else:
                if call.get("id"):
                    tool_buffers[index]["id"] = call["id"]
                if function.get("name"):
                    tool_buffers[index]["name"] = function["name"]
            fragment = function.get("arguments")
            if isinstance(fragment, str) and fragment:
                tool_buffers[index]["args"].append(fragment)
                yield {"type": "tool_call_delta", "id": tool_buffers[index]["id"], "partial_json": fragment}

        if choice.get("finish_reason"):
            finish = choice["finish_reason"]

    blocks: list[dict[str, Any]] = []
    if thinking_parts or reasoning_details:
        thinking_block: dict[str, Any] = {"type": "thinking", "thinking": "".join(thinking_parts)}
        if reasoning_details:
            thinking_block["details"] = reasoning_details
        blocks.append(thinking_block)
    joined = "".join(text_parts)
    if joined:
        blocks.append({"type": "text", "text": joined})
    for index in tool_order:
        call = tool_buffers[index]
        raw = "".join(call["args"])
        tool_input: dict[str, Any]
        if raw.strip():
            try:
                parsed = json.loads(raw)
                tool_input = parsed if isinstance(parsed, dict) else {"_parse_error": "Expected a JSON object", "_raw": raw}
            except json.JSONDecodeError as e:
                tool_input = {"_parse_error": str(e), "_raw": raw}
        else:
            tool_input = {}
        blocks.append({"type": "tool_use", "id": call["id"], "name": call["name"], "input": tool_input})

    details = usage_raw.get("prompt_tokens_details") or {}
    usage = Usage(
        input_tokens=int(usage_raw.get("prompt_tokens") or 0),
        output_tokens=int(usage_raw.get("completion_tokens") or 0),
        cache_read_tokens=details.get("cached_tokens"),
        cache_write_tokens=details.get("cache_write_tokens"),
        cost_usd=usage_raw.get("cost"),
    )
    yield {
        "type": "message_done",
        "message": {"role": "assistant", "content": blocks},
        "stop_reason": stop_reason(finish),
        "usage": usage,
    }


# ── 1.2d: the provider ───────────────────────────────────────────────────────


class OpenRouterProvider:
    name = "openrouter"

    def __init__(
        self,
        api_key: str | None = None,
        # Defaults to OPENROUTER_BASE_URL. Point it at e.g. http://localhost:11434/v1 for Ollama.
        base_url: str | None = None,
        # Optional app attribution, shown on openrouter.ai: sent as X-OpenRouter-Title / HTTP-Referer.
        app_name: str | None = None,
        app_url: str | None = None,
        # Injectable for tests (they pass an httpx.AsyncClient backed by httpx.MockTransport).
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url or OPENROUTER_BASE_URL
        self.app_name = app_name
        self.app_url = app_url
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=15.0))

    # TODO(1.2d): POST the body and stream events back.
    # HINT: URL: f"{self.base_url}/chat/completions"
    # HINT: Headers: "content-type": "application/json",
    #                "authorization": f"Bearer {api_key}" (skip if no key: Ollama doesn't need one),
    #                "X-OpenRouter-Title": app_name, "HTTP-Referer": app_url (each only if set).
    # HINT: Stream the response:
    #           async with self.client.stream("POST", url, json=body, headers=headers) as res:
    #               if res.status_code != 200: ...
    #               async for ev in events_from_openai_stream(parse_sse(res.aiter_bytes())): yield ev
    # HINT: If res.status_code != 200 -> yield {"type": "error", "error": f"{status}: {body text}"}
    #       and return. Read the body with `await res.aread()` then `res.text`: it says
    #       exactly what's wrong. Common ones: 401 bad key, 402 out of credits (or
    #       max_tokens costs more than you have left), 429 rate limited, 400 bad model slug or field.
    # HINT: Wrap it in try/except httpx.HTTPError (and OSError) and yield an error event
    #       on network failure. Never raise out of stream(): the loop expects events.
    # HINT: Abort: check `req.signal is not None and req.signal.is_set()` while iterating;
    #       if set, yield {"type": "error", "error": "aborted"} and return.
    # LATER: retry 429 / 502 / 503 with exponential backoff, honoring `retry-after`.
    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        if req.signal is not None and req.signal.is_set():
            yield {"type": "error", "error": "aborted"}
            return

        url = f"{self.base_url}/chat/completions"
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        if self.app_name:
            headers["X-OpenRouter-Title"] = self.app_name
        if self.app_url:
            headers["HTTP-Referer"] = self.app_url

        try:
            async with self.client.stream("POST", url, json=build_request_body(req), headers=headers) as response:
                if response.status_code != 200:
                    await response.aread()
                    yield {"type": "error", "error": f"{response.status_code}: {response.text}"}
                    return
                async for event in events_from_openai_stream(parse_sse(response.aiter_bytes())):
                    if req.signal is not None and req.signal.is_set():
                        yield {"type": "error", "error": "aborted"}
                        return
                    yield event
        except (httpx.HTTPError, OSError) as e:
            yield {"type": "error", "error": str(e)}
