from __future__ import annotations

import copy
import json
from typing import Any

import httpx

from haaarrr.providers.anthropic import (
    ANTHROPIC_VERSION,
    AnthropicProvider,
    build_request_body,
    events_from_anthropic_stream,
    to_anthropic_messages,
    to_anthropic_tools,
)
from haaarrr.providers.provider import ProviderRequest, StreamEvent, ToolSpec
from haaarrr.types import Message, Usage
from tests.helpers import collect, fixture_events, mock_client, read_fixture

read_spec = ToolSpec(
    name="read_file",
    description="Read a file",
    input_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
)

history: list[Message] = [
    {"role": "user", "content": [{"type": "text", "text": "read the readme"}]},
    {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "I should read it.", "signature": "sig123"},
            {"type": "text", "text": "Reading."},
            {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "README.md"}},
        ],
    },
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "# Hello"}]},
]


def base_req(**over: Any) -> ProviderRequest:
    fields: dict[str, Any] = {
        "model": "claude-opus-5-5",
        "system": "You are a test.",
        "messages": history,
        "tools": [read_spec],
        "max_tokens": 1000,
    }
    fields.update(over)
    return ProviderRequest(**fields)


async def events_for(fixture: str) -> list[StreamEvent]:
    return await collect(events_from_anthropic_stream(fixture_events(read_fixture(fixture))))


def done(events: list[StreamEvent]) -> StreamEvent:
    d = [e for e in events if e["type"] == "message_done"]
    assert len(d) == 1
    return d[0]


def sse_of(*events: str) -> str:
    return "\n\n".join(events) + "\n\n"


# ── 3.3a ─────────────────────────────────────────────────────────────────────


def test_3_3a_tools_use_input_schema_and_eager_streaming() -> None:
    assert to_anthropic_tools([read_spec]) == [
        {
            "name": "read_file",
            "description": "Read a file",
            "input_schema": read_spec.input_schema,
            "eager_input_streaming": True,
        }
    ]


def test_3_3a_messages_round_trip_every_block_type() -> None:
    assert to_anthropic_messages(history) == [
        {"role": "user", "content": [{"type": "text", "text": "read the readme"}]},
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "I should read it.", "signature": "sig123"},
                {"type": "text", "text": "Reading."},
                {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "README.md"}},
            ],
        },
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "# Hello"}]},
    ]


def test_3_3a_is_error_only_when_set() -> None:
    out = to_anthropic_messages(
        [
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "a", "content": "boom", "is_error": True},
                    {"type": "tool_result", "tool_use_id": "b", "content": "ok"},
                ],
            }
        ]
    )
    blocks = out[0]["content"]
    assert blocks[0]["is_error"] is True
    assert "is_error" not in blocks[1]


def test_3_3a_thinking_without_signature_is_dropped_and_details_not_sent() -> None:
    out = to_anthropic_messages(
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "from another provider", "details": [{"type": "reasoning.text"}]},
                    {"type": "thinking", "thinking": "signed", "signature": "s", "details": [{"x": 1}]},
                    {"type": "text", "text": "hi"},
                ],
            }
        ]
    )
    assert out[0]["content"] == [
        {"type": "thinking", "thinking": "signed", "signature": "s"},
        {"type": "text", "text": "hi"},
    ]


def test_3_3a_build_request_body_core_fields() -> None:
    body = build_request_body(base_req(effort="high"))
    assert body["model"] == "claude-opus-5-5"
    assert body["max_tokens"] == 1000
    assert body["stream"] is True
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"] == {"effort": "high"}
    assert body["tools"] == to_anthropic_tools([read_spec])
    assert len(body["messages"]) == 3
    assert "You are a test." in json.dumps(body["system"])


def test_3_3a_omits_tools_and_effort_when_unset() -> None:
    body = build_request_body(base_req(tools=[]))
    assert "tools" not in body
    assert "output_config" not in body


# ── 3.3d ─────────────────────────────────────────────────────────────────────


def test_3_3d_system_is_array_with_cache_control() -> None:
    body = build_request_body(base_req())
    assert body["system"] == [{"type": "text", "text": "You are a test.", "cache_control": {"type": "ephemeral"}}]


def test_3_3d_last_block_of_last_message_marked_without_mutation() -> None:
    before = copy.deepcopy(history)
    body = build_request_body(base_req())
    msgs = body["messages"]
    assert msgs[-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    marked = [b for m in msgs for b in m["content"] if b.get("cache_control")]
    assert len(marked) == 1
    assert history == before


# ── 3.3b ─────────────────────────────────────────────────────────────────────


async def test_3_3b_text_only_stream() -> None:
    events = await events_for("anthropic-text.sse")
    assert [e["text"] for e in events if e["type"] == "text_delta"] == ["Hello", " world"]
    d = done(events)
    assert d["message"] == {"role": "assistant", "content": [{"type": "text", "text": "Hello world"}]}
    assert d["stop_reason"] == "end_turn"
    assert d["usage"].input_tokens == 25
    assert d["usage"].output_tokens == 15
    assert events[-1]["type"] == "message_done"


async def test_3_3b_thinking_text_and_split_tool_json() -> None:
    events = await events_for("anthropic-tool-call.sse")
    assert len([e for e in events if e["type"] == "thinking_delta"]) == 2
    assert {"type": "tool_call_start", "id": "toolu_01A", "name": "read_file"} in events
    assert len([e for e in events if e["type"] == "tool_call_delta"]) >= 3
    d = done(events)
    assert d["stop_reason"] == "tool_use"
    assert d["message"]["content"] == [
        {
            "type": "thinking",
            "thinking": "The user wants the README. I will read it.",
            "signature": "EqQBCgIYAhIM1gbcDa9GJwZA2b3hGgxBdjrkzLoky3dl1pkiMOYds",
        },
        {"type": "text", "text": "Let me look."},
        {"type": "tool_use", "id": "toolu_01A", "name": "read_file", "input": {"path": "README.md", "limit": 50}},
    ]
    assert d["usage"] == Usage(input_tokens=662, output_tokens=89, cache_read_tokens=100, cache_write_tokens=50)


async def test_3_3b_parallel_calls_noarg_tool_and_unicode() -> None:
    d = done(await events_for("anthropic-parallel.sse"))
    assert d["message"]["content"] == [
        {"type": "tool_use", "id": "toolu_01L", "name": "list_files", "input": {}},
        {"type": "tool_use", "id": "toolu_01B", "name": "bash", "input": {"command": 'echo "héllo ✓"'}},
    ]


async def test_3_3b_invalid_tool_json_becomes_parse_error() -> None:
    sse = sse_of(
        'data: {"type":"message_start","message":{"usage":{"input_tokens":1,"output_tokens":1}}}',
        'data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"t1","name":"write_file","input":{}}}',
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\\"path\\": \\"a.txt\\", \\"content\\": \\"trunc"}}',
        'data: {"type":"content_block_stop","index":0}',
        'data: {"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":9}}',
        'data: {"type":"message_stop"}',
    )
    d = done(await collect(events_from_anthropic_stream(fixture_events(sse))))
    assert d["stop_reason"] == "max_tokens"
    block = d["message"]["content"][0]
    assert block["type"] == "tool_use"
    assert isinstance(block["input"]["_parse_error"], str)
    assert block["input"]["_raw"] == '{"path": "a.txt", "content": "trunc'


async def test_3_3b_unknown_stop_reason_and_block_types() -> None:
    sse = sse_of(
        'data: {"type":"message_start","message":{"usage":{"input_tokens":1,"output_tokens":1}}}',
        'data: {"type":"content_block_start","index":0,"content_block":{"type":"redacted_thinking","data":"xyz"}}',
        'data: {"type":"content_block_stop","index":0}',
        'data: {"type":"content_block_start","index":1,"content_block":{"type":"text","text":""}}',
        'data: {"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"hi"}}',
        'data: {"type":"content_block_stop","index":1}',
        'data: {"type":"message_delta","delta":{"stop_reason":"stop_sequence"},"usage":{"output_tokens":2}}',
        'data: {"type":"message_stop"}',
    )
    d = done(await collect(events_from_anthropic_stream(fixture_events(sse))))
    assert d["stop_reason"] == "end_turn"
    assert d["message"]["content"] == [{"type": "text", "text": "hi"}]


async def test_3_3b_error_event() -> None:
    sse = (
        'data: {"type":"message_start","message":{"usage":{"input_tokens":1,"output_tokens":1}}}\n\n'
        'event: error\ndata: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}\n\n'
    )
    events = await collect(events_from_anthropic_stream(fixture_events(sse)))
    errs = [e for e in events if e["type"] == "error"]
    assert len(errs) == 1
    assert "Overloaded" in errs[0]["error"]
    assert not any(e["type"] == "message_done" for e in events)


# ── 3.3c ─────────────────────────────────────────────────────────────────────


async def test_3_3c_posts_with_right_headers_and_streams() -> None:
    seen: dict[str, Any] = {}
    p = AnthropicProvider(
        api_key="sk-test",
        base_url="http://localhost:9999",
        client=mock_client(200, read_fixture("anthropic-text.sse"), seen, 17),
    )
    events = await collect(p.stream(base_req()))
    assert seen["url"] == "http://localhost:9999/v1/messages"
    assert seen["method"] == "POST"
    h = seen["headers"]
    assert h["x-api-key"] == "sk-test"
    assert h["anthropic-version"] == ANTHROPIC_VERSION
    assert h["content-type"] == "application/json"
    assert json.loads(seen["body"])["stream"] is True
    assert done(events)["message"]["content"] == [{"type": "text", "text": "Hello world"}]


async def test_3_3c_bearer_token_when_auth_token_given() -> None:
    seen: dict[str, Any] = {}
    p = AnthropicProvider(auth_token="tok", client=mock_client(200, read_fixture("anthropic-text.sse"), seen, 17))
    await collect(p.stream(base_req()))
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["authorization"] == "Bearer tok"
    assert "x-api-key" not in seen["headers"]


async def test_3_3c_http_errors_become_error_event() -> None:
    seen: dict[str, Any] = {}
    p = AnthropicProvider(api_key="k", client=mock_client(400, '{"error":{"message":"max_tokens: too large"}}', seen))
    events = await collect(p.stream(base_req()))
    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert "400" in events[0]["error"]
    assert "max_tokens: too large" in events[0]["error"]


async def test_3_3c_network_failures_become_error_event() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("ECONNREFUSED")

    p = AnthropicProvider(api_key="k", client=httpx.AsyncClient(transport=httpx.MockTransport(boom)))
    events = await collect(p.stream(base_req()))
    assert events[0]["type"] == "error"
