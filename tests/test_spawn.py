from __future__ import annotations

import asyncio
from typing import Any

import pytest

from haaarrr.agent.loop import AgentOptions
from haaarrr.agents.spawn import MAX_DEPTH, SpawnState, SubagentRunner, TaskTool, decide_spawn, scoped_registry
from haaarrr.agents.tree import AgentTree
from haaarrr.tools.tool import ToolContext, ToolError, ToolRegistry
from haaarrr.trace import Tracer
from haaarrr.types import Usage
from tests.helpers import FakeProvider, Scripted, reply, temp_dir


class Dummy:
    description = "d"
    input_schema: dict[str, Any] = {"type": "object"}

    def __init__(self, name: str, read_only: bool) -> None:
        self.name = name
        self.read_only = read_only

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        return "ok"


def registry(*names: str) -> ToolRegistry:
    r = ToolRegistry()
    for n in names:
        r.register(Dummy(n, n in ("read_file", "grep", "list_files")))
    return r


def test_9_1a_hard_limits_first() -> None:
    d = decide_spawn("x" * 1000, SpawnState(depth=MAX_DEPTH), est_files=50)
    assert (d.spawn, d.reason) == (False, "depth limit reached")
    assert decide_spawn("x", SpawnState(active_children=3)).reason == "too many subagents already running"
    assert decide_spawn("x", SpawnState(tokens_left=100)).reason == "not enough token budget left"


def test_9_1a_parallel_parts() -> None:
    d = decide_spawn("t", SpawnState(), independent_parts=3)
    assert d.spawn and d.reason == "3 independent parts can run in parallel" and d.role == "explorer"
    assert d.tools == ["read_file", "list_files", "grep"] and d.tier == "local"
    w = decide_spawn("t", SpawnState(), independent_parts=2, needs_edit=True)
    assert w.role == "worker" and w.tier == "remote" and "bash" in w.tools


def test_9_1a_many_files_and_small() -> None:
    d = decide_spawn("t", SpawnState(), est_files=8)
    assert d.spawn and d.reason == "reading 8 files would flood my context" and d.role == "explorer"
    s = decide_spawn("short", SpawnState())
    assert (s.spawn, s.reason) == (False, "small task: doing it directly is cheaper")


def test_9_1b_scoped_registry() -> None:
    parent = registry("read_file", "grep", "bash", "task")
    child = scoped_registry(parent, ["read_file", "bash", "task", "write_file"])
    assert sorted(child.names()) == ["bash", "read_file"]


def options(provider: FakeProvider, tools: ToolRegistry, cwd: str) -> AgentOptions:
    return AgentOptions(provider=provider, model="m", system="parent", tools=tools, ctx=ToolContext(cwd=cwd, read_files={"/x"}))


async def test_9_2a_run_returns_final_text_and_tracks_tree() -> None:
    cwd = temp_dir()
    p = FakeProvider([reply("report text", Usage(input_tokens=1, output_tokens=1, cost_usd=0.02))])
    tree = AgentTree()
    t = Tracer()
    runner = SubagentRunner(options(p, registry("read_file", "bash", "write_file"), cwd), tree, t)
    out = await runner.run("scan", "look around", "explorer")
    assert out == "report text"
    node = tree.nodes[0]
    assert (node.name, node.role, node.tier, node.status, node.cost_usd) == ("scan", "explorer", "", "done", 0.02)
    assert node.task == "look around"
    assert t.events[0].kind == "spawn"
    req = p.requests[0]
    assert "explorer subagent" in req.system
    assert [s.name for s in req.tools] == ["read_file"]
    assert req.messages[0]["content"][0] == {"type": "text", "text": "look around"}


async def test_9_2a_failure_and_unknown_role() -> None:
    p = FakeProvider([Scripted(error="500: nope")])
    tree = AgentTree()
    runner = SubagentRunner(options(p, registry("read_file"), temp_dir()), tree)
    out = await runner.run("scan", "go", "explorer")
    assert out.startswith("Subagent stopped: error") and tree.nodes[0].status == "failed"
    with pytest.raises(ToolError, match="Unknown role: wizard"):
        await runner.run("x", "y", "wizard")


async def test_9_2c_writers_are_serialized() -> None:
    running = 0
    peak = 0

    class Slow(FakeProvider):
        async def stream(self, req):  # type: ignore[no-untyped-def]
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.02)
            running -= 1
            async for e in super().stream(req):
                yield e

    def run_all(role: str) -> Any:
        p = Slow([reply("a"), reply("b")])
        runner = SubagentRunner(options(p, registry("read_file", "bash"), temp_dir()), AgentTree())
        return asyncio.gather(runner.run("1", "x", role), runner.run("2", "y", role))

    await run_all("worker")
    assert peak == 1
    peak = 0
    await run_all("explorer")
    assert peak == 2


async def test_9_2b_task_tool_limits_and_slot_release() -> None:
    p = FakeProvider([reply("ok")])
    runner = SubagentRunner(options(p, registry("read_file"), temp_dir()), AgentTree())
    ctx = ToolContext(cwd=temp_dir())
    state = SpawnState()
    tool = TaskTool(runner, state)
    out = await tool.execute({"description": "d", "prompt": "p"}, ctx)
    assert out == "ok" and state.active_children == 0
    for bad, msg in [
        (SpawnState(depth=MAX_DEPTH), "depth limit reached"),
        (SpawnState(active_children=3), "too many subagents already running"),
        (SpawnState(tokens_left=1), "not enough token budget left"),
    ]:
        with pytest.raises(ToolError, match=f"Spawn refused: {msg}"):
            await TaskTool(runner, bad).execute({"description": "d", "prompt": "p"}, ctx)


async def test_9_2b_slot_released_on_crash() -> None:
    runner = SubagentRunner(options(FakeProvider([]), registry("read_file"), temp_dir()), AgentTree())
    state = SpawnState()
    try:
        await TaskTool(runner, state).execute({"description": "d", "prompt": "p", "role": "wizard"}, ToolContext(cwd="."))
    except ToolError:
        pass
    assert state.active_children == 0


async def test_tier_is_labelled_only_when_tiers_have_their_own_model() -> None:
    p = FakeProvider([reply("ok")])
    tree = AgentTree()
    runner = SubagentRunner(
        options(p, registry("read_file"), temp_dir()), tree, tier_providers={"local": (p, "small-model")}
    )
    await runner.run("scan", "go", "explorer")
    assert tree.nodes[0].tier == "local"
    assert p.requests[0].model == "small-model"
