from __future__ import annotations

import json
from typing import Any

from haaarrr.providers.openrouter import (
    OPENROUTER_BASE_URL,
    OpenRouterProvider,
    build_request_body,
    events_from_openai_stream,
    to_openai_messages,
    to_openai_tools,
)
from haaarrr.providers.provider import ProviderRequest, StreamEvent, ToolSpec
from haaarrr.types import Message, Usage
from tests.helpers import collect, fixture_events, mock_client, read_fixture

spec = ToolSpec(
    name="read_file",
    description="Read a file",
    input_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
)


def base_req(**over: Any) -> ProviderRequest:
    fields: dict[str, Any] = {
        "model": "openai/gpt-test",
        "system": "sys",
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        "tools": [spec],
        "max_tokens": 1000,
    }
    fields.update(over)
    return ProviderRequest(**fields)


async def events_for(fixture: str) -> list[StreamEvent]:
    return await collect(events_from_openai_stream(fixture_events(read_fixture(fixture))))


def done(events: list[StreamEvent]) -> StreamEvent:
    d = [e for e in events if e["type"] == "message_done"]
    assert len(d) == 1
    return d[0]


def text_of_events(events: list[StreamEvent], type_: str) -> str:
    return "".join(e["text"] for e in events if e["type"] == type_)


# ── 1.2b ─────────────────────────────────────────────────────────────────────


def test_1_2b_to_openai_tools() -> None:
    assert to_openai_tools([spec]) == [
        {"type": "function", "function": {"name": "read_file", "description": "Read a file", "parameters": spec.input_schema}}
    ]


def test_1_2b_to_openai_messages_full_conversation() -> None:
    messages: list[Message] = [
        {"role": "user", "content": [{"type": "text", "text": "hi"}]},
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "hmm", "signature": "s"},
                {"type": "text", "text": "Reading two files."},
                {"type": "tool_use", "id": "c1", "name": "read_file", "input": {"path": "a"}},
                {"type": "tool_use", "id": "c2", "name": "read_file", "input": {"path": "b"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "A"},
                {"type": "tool_result", "tool_use_id": "c2", "content": "B", "is_error": True},
            ],
        },
        {"role": "assistant", "content": [{"type": "text", "text": "Done."}]},
    ]
    assert to_openai_messages("sys", messages) == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "Reading two files.",
            "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": '{"path":"a"}'}},
                {"id": "c2", "type": "function", "function": {"name": "read_file", "arguments": '{"path":"b"}'}},
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "A"},
        {"role": "tool", "tool_call_id": "c2", "content": "B"},
        {"role": "assistant", "content": "Done."},
    ]


def test_1_2b_assistant_with_only_tool_calls_has_null_content() -> None:
    out = to_openai_messages(
        "s", [{"role": "assistant", "content": [{"type": "tool_use", "id": "x", "name": "list_files", "input": {}}]}]
    )
    assert out[1] == {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "x", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}],
    }


def test_1_2b_tool_results_come_before_user_text() -> None:
    out = to_openai_messages(
        "s",
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "also, hurry"},
                    {"type": "tool_result", "tool_use_id": "c1", "content": "A"},
                ],
            }
        ],
    )
    assert out[1:] == [
        {"role": "tool", "tool_call_id": "c1", "content": "A"},
        {"role": "user", "content": "also, hurry"},
    ]


def test_1_2b_build_request_body_basics() -> None:
    body = build_request_body(base_req())
    assert body["model"] == "openai/gpt-test"
    assert body["max_tokens"] == 1000
    assert body["stream"] is True
    assert body["messages"] == to_openai_messages("sys", base_req().messages)
    assert body["tools"] == to_openai_tools([spec])
    assert "stream_options" not in body
    assert "usage" not in body


def test_1_2b_build_request_body_omits_tools_when_none() -> None:
    assert "tools" not in build_request_body(base_req(tools=[]))


# ── 1.2c ─────────────────────────────────────────────────────────────────────


async def test_1_2c_recorded_tool_call_stream() -> None:
    events = await events_for("openrouter-tool-call.sse")
    assert text_of_events(events, "text_delta") == "Checking the file."
    assert {"type": "text_delta", "text": ""} not in events
    assert {"type": "tool_call_start", "id": "toolu_01abc", "name": "read_file"} in events
    assert {"type": "tool_call_start", "id": "toolu_01def", "name": "list_files"} in events
    assert {"type": "tool_call_delta", "id": "toolu_01abc", "partial_json": '{"path":'} in events
    d = done(events)
    assert d["stop_reason"] == "tool_use"
    assert d["message"] == {
        "role": "assistant",
        "content": [
            {"type": "text", "text": "Checking the file."},
            {"type": "tool_use", "id": "toolu_01abc", "name": "read_file", "input": {"path": "src/a.ts"}},
            {"type": "tool_use", "id": "toolu_01def", "name": "list_files", "input": {}},
        ],
    }
    assert d["usage"] == Usage(
        input_tokens=1200, output_tokens=30, cache_read_tokens=1000, cache_write_tokens=150, cost_usd=0.00405
    )


async def test_1_2c_message_done_is_last_event() -> None:
    events = await events_for("openrouter-tool-call.sse")
    assert events[-1]["type"] == "message_done"


async def test_1_2c_finish_reason_mapping() -> None:
    cases = [("stop", "end_turn"), ("length", "max_tokens"), ("content_filter", "refusal"), ("something_new", "end_turn")]
    for finish, expected in cases:
        sse = (
            'data: {"choices":[{"index":0,"delta":{"content":"x"},"finish_reason":null}]}\n\n'
            f'data: {{"choices":[{{"index":0,"delta":{{}},"finish_reason":"{finish}"}}]}}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\n'
            "data: [DONE]\n\n"
        )
        d = done(await collect(events_from_openai_stream(fixture_events(sse))))
        assert d["stop_reason"] == expected
        assert d["message"]["content"] == [{"type": "text", "text": "x"}]
        assert d["usage"] == Usage(input_tokens=3, output_tokens=1)


async def test_1_2c_invalid_tool_json_becomes_parse_error() -> None:
    sse = (
        'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"write_file","arguments":"{\\"path\\": \\"a"}}]},"finish_reason":null}]}\n\n'
        'data: {"choices":[{"index":0,"delta":{},"finish_reason":"length"}]}\n\n'
        "data: [DONE]\n\n"
    )
    d = done(await collect(events_from_openai_stream(fixture_events(sse))))
    assert d["stop_reason"] == "max_tokens"
    block = d["message"]["content"][0]
    assert block["type"] == "tool_use"
    assert isinstance(block["input"]["_parse_error"], str)
    assert block["input"]["_raw"] == '{"path": "a'


async def test_1_2c_stream_without_done_still_finishes() -> None:
    sse = 'data: {"choices":[{"index":0,"delta":{"content":"hi"},"finish_reason":"stop"}]}\n\n'
    d = done(await collect(events_from_openai_stream(fixture_events(sse))))
    assert d["message"]["content"] == [{"type": "text", "text": "hi"}]


async def test_1_2c_mid_stream_error() -> None:
    events = await events_for("openrouter-error.sse")
    assert {"type": "text_delta", "text": "Partial"} in events
    errs = [e for e in events if e["type"] == "error"]
    assert len(errs) == 1
    assert "Provider returned error" in errs[0]["error"]
    assert not any(e["type"] == "message_done" for e in events)


# ── 1.2d ─────────────────────────────────────────────────────────────────────


async def test_1_2d_posts_with_bearer_auth_and_attribution() -> None:
    seen: dict[str, Any] = {}
    p = OpenRouterProvider(
        api_key="sk-or-test",
        app_name="haaarrr",
        app_url="https://github.com/me/haaarrr",
        client=mock_client(200, read_fixture("openrouter-tool-call.sse"), seen),
    )
    events = await collect(p.stream(base_req()))
    assert seen["url"] == f"{OPENROUTER_BASE_URL}/chat/completions"
    assert seen["method"] == "POST"
    h = seen["headers"]
    assert h["authorization"] == "Bearer sk-or-test"
    assert h["content-type"] == "application/json"
    assert h["x-openrouter-title"] == "haaarrr"
    assert h["http-referer"] == "https://github.com/me/haaarrr"
    assert json.loads(seen["body"]) == build_request_body(base_req())
    assert done(events)["stop_reason"] == "tool_use"


async def test_1_2d_custom_base_url_and_no_key() -> None:
    seen: dict[str, Any] = {}
    p = OpenRouterProvider(
        base_url="http://localhost:11434/v1",
        client=mock_client(200, read_fixture("openrouter-tool-call.sse"), seen),
    )
    await collect(p.stream(base_req()))
    assert seen["url"] == "http://localhost:11434/v1/chat/completions"
    assert "authorization" not in seen["headers"]
    assert "x-openrouter-title" not in seen["headers"]


async def test_1_2d_http_errors_become_error_event() -> None:
    seen: dict[str, Any] = {}
    p = OpenRouterProvider(
        api_key="k",
        client=mock_client(402, '{"error":{"code":402,"message":"Insufficient credits"}}', seen),
    )
    events = await collect(p.stream(base_req()))
    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert "402" in events[0]["error"]
    assert "Insufficient credits" in events[0]["error"]


async def test_1_2d_network_failures_become_error_event() -> None:
    import httpx

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    p = OpenRouterProvider(api_key="k", client=httpx.AsyncClient(transport=httpx.MockTransport(boom)))
    events = await collect(p.stream(base_req()))
    assert len(events) == 1
    assert events[0]["type"] == "error"


# ── 3.1 / 3.2 ────────────────────────────────────────────────────────────────


def test_3_1_anthropic_models_get_cache_control() -> None:
    body = build_request_body(base_req(model="anthropic/claude-sonnet-5.5"))
    assert body["cache_control"] == {"type": "ephemeral"}


def test_3_1_other_models_do_not() -> None:
    assert "cache_control" not in build_request_body(base_req(model="openai/gpt-test"))


def test_3_2_effort_becomes_reasoning() -> None:
    assert build_request_body(base_req(effort="high"))["reasoning"] == {"effort": "high"}
    assert "reasoning" not in build_request_body(base_req())


async def test_3_2_streamed_reasoning_becomes_thinking_block_with_details() -> None:
    events = await events_for("openrouter-reasoning.sse")
    assert text_of_events(events, "thinking_delta") == "The user wants the README."
    assert text_of_events(events, "text_delta") == "On it."
    d = done(events)
    assert d["stop_reason"] == "end_turn"
    assert d["message"]["content"] == [
        {
            "type": "thinking",
            "thinking": "The user wants the README.",
            "details": [
                {"type": "reasoning.text", "text": "The user wants ", "format": "anthropic-claude-v1", "index": 0},
                {"type": "reasoning.text", "text": "the README.", "format": "anthropic-claude-v1", "index": 0},
                {"type": "reasoning.text", "signature": "EqQBCgIYAhIM1gbcDa9G", "format": "anthropic-claude-v1", "index": 0},
            ],
        },
        {"type": "text", "text": "On it."},
    ]


def test_3_2_reasoning_details_sent_back_unchanged() -> None:
    details = [{"type": "reasoning.encrypted", "data": "abc", "index": 0}]
    out = to_openai_messages(
        "s",
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "", "details": details},
                    {"type": "tool_use", "id": "c1", "name": "list_files", "input": {}},
                ],
            }
        ],
    )
    assert out[1] == {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}],
        "reasoning_details": details,
    }
