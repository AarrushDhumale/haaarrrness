from __future__ import annotations

import asyncio
from typing import Any

from haaarrr.agent.context import dedupe_reads, should_compact_mid_turn, trim_stale_results
from haaarrr.agent.loop import AgentOptions
from haaarrr.agent.parallel import batch_calls, execute_calls
from haaarrr.bench import CountingProvider, format_table
from haaarrr.budget import Budget
from haaarrr.providers.provider import ProviderRequest
from haaarrr.providers.retry import RetryingProvider, backoff_delay, is_retryable
from haaarrr.tools.tool import ToolContext, ToolRegistry
from haaarrr.types import Message, ToolUseBlock, Usage
from tests.helpers import FakeProvider, Scripted, collect, reply, temp_dir


# ── 10.1 ─────────────────────────────────────────────────────────────────────
async def test_10_1a_counting() -> None:
    cp = CountingProvider(FakeProvider([reply("a", Usage(input_tokens=5, output_tokens=2)), reply("b")]))
    req = ProviderRequest(model="m", system="sys", messages=[], tools=[], max_tokens=1)
    evs = await collect(cp.stream(req))
    await collect(cp.stream(req))
    assert evs[-1]["type"] == "message_done"
    assert cp.requests == 2 and cp.input_tokens == 15 and cp.output_tokens == 7
    assert cp.chars_sent == 2 * (len("[]") + len("sys"))


def test_10_1b_table() -> None:
    out = format_table([("baseline", {"requests": 12, "chars_sent": 40000}), ("fast", {"requests": 5, "chars_sent": 1234.5})])
    lines = out.splitlines()
    assert lines[0] == "name      requests  chars_sent"
    assert lines[1] == "--------  --------  ----------"
    assert lines[2] == "baseline        12      40,000"
    assert lines[3] == "fast             5  1,234.5000"


# ── 10.2 ─────────────────────────────────────────────────────────────────────
class Probe:
    description = "d"
    input_schema: dict[str, Any] = {"type": "object"}

    def __init__(self, name: str, read_only: bool, log: list[str], delay: float = 0.0) -> None:
        self.name, self.read_only, self.log, self.delay = name, read_only, log, delay

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        self.log.append(f"start {input['n']}")
        await asyncio.sleep(self.delay)
        self.log.append(f"end {input['n']}")
        return f"r{input['n']}"


def opts(log: list[str]) -> AgentOptions:
    reg = ToolRegistry()
    reg.register(Probe("read_file", True, log, 0.02))
    reg.register(Probe("edit_file", False, log, 0.0))
    return AgentOptions(provider=FakeProvider([]), model="m", system="s", tools=reg, ctx=ToolContext(cwd=temp_dir()))


def c(i: int, name: str) -> ToolUseBlock:
    return {"type": "tool_use", "id": f"id{i}", "name": name, "input": {"n": i}}


def test_10_2a_batches() -> None:
    o = opts([])
    calls = [c(1, "read_file"), c(2, "read_file"), c(3, "edit_file"), c(4, "read_file"), c(5, "nope")]
    got = batch_calls(calls, o)
    assert [[x["id"] for x in b] for b in got] == [["id1", "id2"], ["id3"], ["id4"], ["id5"]]


async def test_10_2b_parallel_and_ordered() -> None:
    log: list[str] = []
    o = opts(log)
    res = await execute_calls([c(1, "read_file"), c(2, "read_file"), c(3, "edit_file")], o)
    assert [r["content"] for r in res] == ["r1", "r2", "r3"]
    assert [r["tool_use_id"] for r in res] == ["id1", "id2", "id3"]
    assert log.index("start 2") < log.index("end 1")  # reads overlapped
    assert log.index("start 3") > log.index("end 2")  # the edit waited


# ── 10.3 ─────────────────────────────────────────────────────────────────────
def test_10_3a_retryable() -> None:
    for e in ["429: slow down", "503: bad gateway", "500: x", "request timed out", "Connection reset"]:
        assert is_retryable(e), e
    for e in ["400: bad", "401: no", "402: pay", "404: none", "aborted", "5: odd"]:
        assert not is_retryable(e), e


def test_10_3b_backoff() -> None:
    assert backoff_delay(0, lambda: 1.0) == 0.5
    assert backoff_delay(3, lambda: 0.5) == 2.0
    assert backoff_delay(20, lambda: 1.0) == 30.0
    assert backoff_delay(2, lambda: 0.0) == 0.0


async def test_10_3c_retries_then_succeeds() -> None:
    slept: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(s)

    inner = FakeProvider([Scripted(error="429: slow"), Scripted(error="503: x"), reply("ok")])
    p = RetryingProvider(inner, max_retries=3, sleep=sleep, rng=lambda: 1.0)
    evs = await collect(p.stream(ProviderRequest(model="m", system="", messages=[], tools=[], max_tokens=1)))
    assert [e["type"] for e in evs] == ["text_delta", "message_done"]
    assert slept == [0.5, 1.0] and len(inner.requests) == 3


async def test_10_3c_gives_up_and_skips_permanent_errors() -> None:
    async def sleep(s: float) -> None: ...

    req = ProviderRequest(model="m", system="", messages=[], tools=[], max_tokens=1)
    inner = FakeProvider([Scripted(error="429: a")] * 3)
    evs = await collect(RetryingProvider(inner, max_retries=2, sleep=sleep).stream(req))
    assert evs == [{"type": "error", "error": "429: a"}] and len(inner.requests) == 3
    inner = FakeProvider([Scripted(error="401: key")])
    evs = await collect(RetryingProvider(inner, max_retries=2, sleep=sleep).stream(req))
    assert evs == [{"type": "error", "error": "401: key"}] and len(inner.requests) == 1


# ── 10.4 ─────────────────────────────────────────────────────────────────────
def tr(i: str, content: str) -> Message:
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": content}]}


def rd(i: str, path: str) -> Message:
    return {"role": "assistant", "content": [{"type": "tool_use", "id": i, "name": "read_file", "input": {"path": path}}]}


def test_10_4a_trim_old_only() -> None:
    msgs = [tr("a", "x" * 5000), tr("b", "y" * 5000), tr("c", "z" * 5000)]
    out = trim_stale_results(msgs, keep_recent=1, max_chars=100)
    assert len(out[0]["content"][0]["content"]) < 300  # type: ignore[typeddict-item]
    assert len(out[1]["content"][0]["content"]) < 300  # type: ignore[typeddict-item]
    assert out[2] == msgs[2]
    assert len(msgs[0]["content"][0]["content"]) == 5000  # type: ignore[typeddict-item]


def test_10_4b_dedupe() -> None:
    msgs = [rd("1", "a.py"), tr("1", "v1"), rd("2", "a.py"), tr("2", "v1"), rd("3", "b.py"), tr("3", "v1"),
            rd("4", "a.py"), tr("4", "v2"), rd("5", "a.py"), tr("5", "v2")]
    out = dedupe_reads(msgs)
    texts = [m["content"][0].get("content") for m in out if m["role"] == "user"]
    gone = "(unchanged: see the later read of a.py)"
    assert texts == [gone, "v1", "v1", gone, "v2"]
    assert msgs[1]["content"][0]["content"] == "v1"  # type: ignore[typeddict-item]


def test_10_4c_threshold() -> None:
    big = [tr("a", "x" * 4000)]  # ~1000 tokens
    assert should_compact_mid_turn(big, 1000) is True
    assert should_compact_mid_turn(big, 100_000) is False
    assert should_compact_mid_turn(big, 1500, threshold=0.5) is True


# ── 10.5 ─────────────────────────────────────────────────────────────────────
def test_10_5_budget() -> None:
    b = Budget(max_cost_usd=1.0)
    assert b.exceeded() is None
    b.add(Usage(input_tokens=1200, output_tokens=300))
    assert not b.used.cost_usd
    b.add(Usage(input_tokens=0, output_tokens=0, cost_usd=0.0123))
    assert (b.used.input_tokens, b.used.output_tokens, b.used.cost_usd) == (1200, 300, 0.0123)
    assert b.status_line() == "1200 in / 300 out tokens · $0.0123 / $1.00"
    b.add(Usage(cost_usd=1.0))
    assert b.exceeded() == "cost limit reached: $1.0123 of $1.00"


def test_10_5_token_limit_and_plain_status() -> None:
    b = Budget(max_tokens=100)
    b.add(Usage(input_tokens=60, output_tokens=40))
    assert b.exceeded() == "token limit reached: 100 of 100"
    assert b.status_line() == "60 in / 40 out tokens"
