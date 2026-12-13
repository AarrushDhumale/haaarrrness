from __future__ import annotations

import asyncio
from typing import Any

from haaarrr.agent.loop import AgentOptions, LoopCallbacks, execute_tool_call, run_turn
from haaarrr.tools.tool import ToolContext, ToolError, ToolRegistry, new_tool_context
from haaarrr.types import ContentBlock, Message, ToolUseBlock, Usage
from tests.helpers import FakeProvider, Scripted


# ── fake tools ───────────────────────────────────────────────────────────────
class EchoTool:
    name = "echo"
    description = "Echo text back"
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }
    read_only = True

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        return f"echo: {input['text']}"


class FailTool:
    name = "fail"
    description = "Always fails"
    input_schema: dict[str, Any] = {"type": "object", "properties": {}}
    read_only = True

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        raise ToolError("it broke")


class SpyTool:
    name = "spy"
    description = "Records that it ran"
    input_schema: dict[str, Any] = {"type": "object", "properties": {"text": {"type": "string"}}}
    read_only = False

    def __init__(self) -> None:
        self.ran = False

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        self.ran = True
        return "ran"


class DenyAll:
    async def check(self, call: ToolUseBlock) -> bool:
        return False


def call(id: str, name: str, input: dict[str, Any] | None = None) -> ToolUseBlock:
    return {"type": "tool_use", "id": id, "name": name, "input": input or {}}


def assistant(*content: ContentBlock) -> Message:
    return {"role": "assistant", "content": list(content)}


def say(t: str) -> Message:
    return assistant({"type": "text", "text": t})


def make(replies: list[Scripted], **over: Any) -> tuple[AgentOptions, FakeProvider]:
    provider = FakeProvider(replies)
    fields: dict[str, Any] = {
        "provider": provider,
        "model": "test-model",
        "system": "sys",
        "tools": ToolRegistry([EchoTool(), FailTool()]),
        "ctx": new_tool_context("/tmp"),
    }
    fields.update(over)
    return AgentOptions(**fields), provider


# ── 1.3a ─────────────────────────────────────────────────────────────────────


async def test_1_3a_runs_tool_and_returns_matching_result() -> None:
    o, _ = make([])
    assert await execute_tool_call(call("t1", "echo", {"text": "hi"}), o) == {
        "type": "tool_result",
        "tool_use_id": "t1",
        "content": "echo: hi",
    }


async def test_1_3a_unknown_tool() -> None:
    o, _ = make([])
    r = await execute_tool_call(call("t1", "nope"), o)
    assert r.get("is_error") is True
    assert r["tool_use_id"] == "t1"
    assert "Unknown tool: nope" in r["content"]
    assert "echo" in r["content"]


async def test_1_3a_parse_error_input() -> None:
    o, _ = make([])
    r = await execute_tool_call(call("t1", "echo", {"_parse_error": "Unexpected end", "_raw": '{"te'}), o)
    assert r.get("is_error") is True
    assert "Invalid JSON" in r["content"]


async def test_1_3a_missing_required_field() -> None:
    o, _ = make([])
    r = await execute_tool_call(call("t1", "echo", {}), o)
    assert r.get("is_error") is True
    assert "text" in r["content"]


async def test_1_3a_thrown_errors_become_results() -> None:
    o, _ = make([])
    r = await execute_tool_call(call("t1", "fail"), o)
    assert r["type"] == "tool_result"
    assert r["tool_use_id"] == "t1"
    assert r.get("is_error") is True
    assert "it broke" in r["content"]


async def test_1_3a_permission_denied_does_not_run_tool() -> None:
    spy = SpyTool()
    o, _ = make([], tools=ToolRegistry([spy]), permissions=DenyAll())
    r = await execute_tool_call(call("t1", "spy", {"text": "x"}), o)
    assert spy.ran is False
    assert r.get("is_error") is True
    assert "Permission denied" in r["content"]


# ── 1.3b ─────────────────────────────────────────────────────────────────────


async def test_1_3b_plain_text_reply() -> None:
    o, provider = make([Scripted(message=say("Hello!"))])
    history: list[Message] = []
    r = await run_turn(history, "hi", o)
    assert r.stop_reason == "end_turn"
    assert r.iterations == 1
    assert history == [{"role": "user", "content": [{"type": "text", "text": "hi"}]}, say("Hello!")]
    assert provider.requests[0].model == "test-model"
    assert provider.requests[0].system == "sys"
    assert [t.name for t in provider.requests[0].tools] == ["echo", "fail"]


async def test_1_3b_tool_call_then_final_answer() -> None:
    o, provider = make([Scripted(message=assistant(call("t1", "echo", {"text": "yo"}))), Scripted(message=say("Done."))])
    history: list[Message] = []
    r = await run_turn(history, "go", o)
    assert r.stop_reason == "end_turn"
    assert r.iterations == 2
    assert len(history) == 4
    assert history[2] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "echo: yo"}],
    }
    assert len(provider.requests[1].messages) == 3


async def test_1_3b_parallel_calls_one_user_message_in_order() -> None:
    o, _ = make(
        [
            Scripted(message=assistant(call("a", "echo", {"text": "1"}), call("b", "fail"), call("c", "echo", {"text": "3"}))),
            Scripted(message=say("ok")),
        ]
    )
    history: list[Message] = []
    await run_turn(history, "go", o)
    results = history[2]["content"]
    assert [b["tool_use_id"] for b in results if b["type"] == "tool_result"] == ["a", "b", "c"]
    assert results[1].get("is_error") is True


async def test_1_3b_accepts_message_input_and_existing_history() -> None:
    o, _ = make([Scripted(message=say("again"))])
    history: list[Message] = [{"role": "user", "content": [{"type": "text", "text": "old"}]}, say("old reply")]
    await run_turn(history, {"role": "user", "content": [{"type": "text", "text": "new"}]}, o)
    assert len(history) == 4


async def test_1_3b_sums_usage_including_cost() -> None:
    o, _ = make(
        [
            Scripted(message=assistant(call("t1", "echo", {"text": "x"})), usage=Usage(input_tokens=100, output_tokens=10, cost_usd=0.5)),
            Scripted(message=say("ok"), usage=Usage(input_tokens=200, output_tokens=20, cost_usd=0.25)),
        ]
    )
    r = await run_turn([], "go", o)
    assert r.usage.input_tokens == 300
    assert r.usage.output_tokens == 30
    assert r.usage.cost_usd == 0.75


async def test_1_3b_callbacks() -> None:
    seen: list[str] = []
    appended: list[Message] = []

    async def on_message(m: Message) -> None:
        appended.append(m)

    cb = LoopCallbacks(
        on_event=lambda e: seen.append(f"event:{e['type']}"),
        on_tool_start=lambda c: seen.append(f"start:{c['id']}"),
        on_tool_end=lambda c, r: seen.append(f"end:{c['id']}"),
        on_message=on_message,
    )
    o, _ = make([Scripted(message=assistant(call("t1", "echo", {"text": "x"}))), Scripted(message=say("ok"))], callbacks=cb)
    history: list[Message] = []
    await run_turn(history, "go", o)
    assert "start:t1" in seen
    assert seen.index("start:t1") < seen.index("end:t1")
    assert "event:message_done" in seen
    assert appended == history


async def test_1_3b_sync_on_message_callback_also_works() -> None:
    appended: list[Message] = []
    cb = LoopCallbacks(on_message=appended.append)
    o, _ = make([Scripted(message=say("ok"))], callbacks=cb)
    history: list[Message] = []
    await run_turn(history, "go", o)
    assert appended == history


async def test_1_3b_provider_error() -> None:
    o, _ = make([Scripted(error="529: overloaded")])
    r = await run_turn([], "go", o)
    assert r.stop_reason == "error"
    assert r.error is not None and "overloaded" in r.error


async def test_1_3b_max_tokens_with_tool_call_does_not_run_tools() -> None:
    spy = SpyTool()
    o, _ = make(
        [Scripted(message=assistant(call("t1", "spy", {"text": "x"})), stop_reason="max_tokens")],
        tools=ToolRegistry([spy]),
    )
    r = await run_turn([], "go", o)
    assert r.stop_reason == "max_tokens"
    assert spy.ran is False


async def test_1_3b_stops_at_max_iterations() -> None:
    replies = [Scripted(message=assistant(call(f"t{i}", "echo", {"text": "again"}))) for i in range(5)]
    o, _ = make(replies, max_iterations=3)
    history: list[Message] = []
    r = await run_turn(history, "go", o)
    assert r.stop_reason == "max_iterations"
    assert r.iterations == 3
    # every tool_use still has its tool_result
    assert history[-1]["content"][0]["type"] == "tool_result"


# ── 2.5 ──────────────────────────────────────────────────────────────────────


async def test_2_5_already_aborted_signal() -> None:
    sig = asyncio.Event()
    sig.set()
    o, provider = make([Scripted(message=say("never"))], signal=sig)
    r = await run_turn([], "go", o)
    assert r.stop_reason == "aborted"
    assert len(provider.requests) == 0


async def test_2_5_abort_during_model_call_interrupts_pending_tools() -> None:
    sig = asyncio.Event()
    spy = SpyTool()
    o, _ = make(
        [
            Scripted(
                message=assistant(call("a", "spy", {"text": "1"}), call("b", "spy", {"text": "2"})),
                on_request=lambda req: sig.set(),
            )
        ],
        tools=ToolRegistry([spy]),
        signal=sig,
    )
    history: list[Message] = []
    r = await run_turn(history, "go", o)
    assert r.stop_reason == "aborted"
    assert spy.ran is False
    last = history[-1]
    assert last["role"] == "user"
    results = [b for b in last["content"] if b["type"] == "tool_result"]
    assert [b["tool_use_id"] for b in results] == ["a", "b"]
    for b in results:
        assert b.get("is_error") is True
        assert "Interrupted" in b["content"]


async def test_2_5_provider_error_after_abort_is_aborted() -> None:
    sig = asyncio.Event()
    o, _ = make([Scripted(error="aborted", on_request=lambda req: sig.set())], signal=sig)
    r = await run_turn([], "go", o)
    assert r.stop_reason == "aborted"


