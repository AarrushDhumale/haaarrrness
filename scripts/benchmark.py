"""benchmark.py: before/after numbers for stage 10.   [GIVEN]

    python scripts/benchmark.py

Three fixed scenarios, no network, no API key. It uses YOUR implementations
(execute_calls, dedupe_reads, trim_stale_results, Router, CountingProvider,
format_table), so it only runs once stages 7 and 10 work.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haaarrr.agent.context import dedupe_reads, trim_stale_results  # noqa: E402
from haaarrr.agent.loop import AgentOptions, execute_tool_call  # noqa: E402
from haaarrr.agent.parallel import execute_calls  # noqa: E402
from haaarrr.bench import CountingProvider, format_table  # noqa: E402
from haaarrr.providers.provider import ProviderRequest  # noqa: E402
from haaarrr.routing import Router  # noqa: E402
from haaarrr.tools.tool import ToolContext, ToolRegistry  # noqa: E402
from haaarrr.types import Message, ToolUseBlock  # noqa: E402
from tests.helpers import FakeProvider, reply  # noqa: E402


class SlowRead:
    """A read-only tool that takes 50 ms, like a real disk or network read."""

    name = "read_file"
    description = "slow read"
    input_schema: dict[str, Any] = {"type": "object"}
    read_only = True

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        await asyncio.sleep(0.05)
        return "x" * 4000


def make_opts() -> AgentOptions:
    return AgentOptions(
        provider=FakeProvider([]), model="m", system="", tools=ToolRegistry([SlowRead()]), ctx=ToolContext(cwd=".")
    )


def read_call(i: int, path: str) -> ToolUseBlock:
    return {"type": "tool_use", "id": f"t{i}", "name": "read_file", "input": {"path": path}}


async def scenario_parallel() -> list[tuple[str, dict[str, float]]]:
    opts = make_opts()
    calls = [read_call(i, f"f{i}.py") for i in range(6)]
    t0 = time.perf_counter()
    for c in calls:
        await execute_tool_call(c, opts)
    serial = time.perf_counter() - t0
    t0 = time.perf_counter()
    await execute_calls(calls, opts)
    parallel = time.perf_counter() - t0
    return [("6 reads: one by one", {"wall_seconds": serial}), ("6 reads: execute_calls", {"wall_seconds": parallel})]


def history(iterations: int) -> list[list[Message]]:
    """The history the model sees at each iteration of a turn that re-reads the same two files."""
    msgs: list[Message] = [{"role": "user", "content": [{"type": "text", "text": "fix the bug"}]}]
    snapshots: list[list[Message]] = []
    for i in range(iterations):
        snapshots.append(list(msgs))
        path = f"f{i % 4}.py"
        msgs.append({"role": "assistant", "content": [read_call(i, path)]})
        msgs.append(
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": f"# {path}\n" + "x" * 4000}]}
        )
    return snapshots


async def sent_chars(transform: Any) -> tuple[int, int]:
    counter = CountingProvider(FakeProvider([reply("ok") for _ in range(12)]))
    for snap in history(12):
        req = ProviderRequest(model="m", system="s", messages=transform(snap), tools=[], max_tokens=10)
        async for _ in counter.stream(req):
            pass
    return counter.requests, counter.chars_sent


async def scenario_context() -> list[tuple[str, dict[str, float]]]:
    rows: list[tuple[str, dict[str, float]]] = []
    for name, fn in [
        ("12 iterations: resend all", lambda m: m),
        ("+ dedupe_reads", dedupe_reads),
        ("+ dedupe + trim_stale", lambda m: trim_stale_results(dedupe_reads(m), keep_recent=4, max_chars=400)),
    ]:
        requests, chars = await sent_chars(fn)
        rows.append((name, {"requests": requests, "chars_sent": chars}))
    return rows


def scenario_routing() -> list[tuple[str, dict[str, float]]]:
    price = 0.01  # dollars per step on the remote model; local is free
    steps: list[tuple[str, str, bool]] = (
        [("title", "", False)] * 3
        + [("summarize", "", False)] * 4
        + [("compaction", "", False)] * 2
        + [("classify", "", False)] * 5
        + [("chat", "what does this function do?", False)] * 3
        + [("code", "refactor the parser across three modules and fix the failing tests", True)] * 3
    )
    router = Router(remote_model="big", local_model="small")
    remote = sum(1 for kind, text, edit in steps if router.route(kind, text, edit).tier == "remote")  # type: ignore[arg-type, misc]
    result: list[tuple[str, dict[str, float]]] = [
        ("20 steps: all remote", {"remote_steps": len(steps), "cost_usd": len(steps) * price}),
        ("20 steps: routed", {"remote_steps": remote, "cost_usd": remote * price}),
    ]
    return result


async def main() -> None:
    print("1. Parallel read-only tool calls\n" + format_table(await scenario_parallel()))
    print("\n2. Context re-sent every iteration\n" + format_table(await scenario_context()))
    print("\n3. Local/remote routing\n" + format_table(scenario_routing()))
    print(json.dumps({"note": "numbers are for this fixed fixture, not a claim about real models"}))


if __name__ == "__main__":
    asyncio.run(main())
