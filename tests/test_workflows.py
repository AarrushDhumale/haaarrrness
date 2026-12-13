from __future__ import annotations

import asyncio

from haaarrr.providers.provider import ProviderRequest
from haaarrr.trace import Tracer
from haaarrr.workflows import patterns
from haaarrr.workflows.base import WorkflowContext
from haaarrr.workflows.selector import heuristic_choice, parse_choice, select_workflow
from tests.helpers import EchoProvider, FakeProvider, reply


def last(req: ProviderRequest) -> str:
    c = req.messages[-1]["content"][0]
    return c["text"] if c["type"] == "text" else ""


def ctx(p: object, tracer: Tracer | None = None) -> WorkflowContext:
    return WorkflowContext(provider=p, model="m", tracer=tracer)  # type: ignore[arg-type]


async def test_8_1a_prompt_chain() -> None:
    p = FakeProvider([reply("draft"), reply("better")])
    r = await patterns.prompt_chain("write", ctx(p), ["one", "two"])
    assert r.text == "better" and r.steps_run == ["stage 1", "stage 2"]
    assert "Previous output:\ndraft" in last(p.requests[1])
    assert "Previous output" not in last(p.requests[0])
    assert r.usage.input_tokens == 20


async def test_8_1b_route() -> None:
    p = FakeProvider([reply(" Code "), reply("answer")])
    r = await patterns.route_workflow("q", ctx(p), {"code": "CODE SYS", "default": "DEF"})
    assert r.text == "answer" and r.steps_run == ["classify", "handle:code"]
    assert p.requests[1].system == "CODE SYS"


async def test_8_1b_unknown_label_uses_default() -> None:
    p = FakeProvider([reply("weird"), reply("answer")])
    r = await patterns.route_workflow("q", ctx(p), {"code": "C", "default": "DEF"})
    assert r.steps_run == ["classify", "handle:default"] and p.requests[1].system == "DEF"


async def test_8_1c_sections_keep_order_and_run_concurrently() -> None:
    running = 0
    peak = 0

    async def go() -> None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1

    class Slow(EchoProvider):
        async def stream(self, req: ProviderRequest):  # type: ignore[no-untyped-def]
            await go()
            async for e in super().stream(req):
                yield e

    p = Slow(lambda r: "A:" + last(r))
    res = await patterns.parallel_sections(["x", "y", "z"], ctx(p))
    assert res.text == "A:x\n\nA:y\n\nA:z" and res.steps_run == ["parallel x3"]
    assert peak == 3


async def test_8_1c_empty() -> None:
    p = FakeProvider([])
    assert (await patterns.parallel_sections([], ctx(p))).text == ""
    assert p.requests == []


async def test_8_1d_vote() -> None:
    answers = iter(["Yes", "no", "yes"])
    p = EchoProvider(lambda r: next(answers))
    r = await patterns.vote("q", ctx(p), 3)
    assert r.text == "Yes" and r.steps_run == ["vote x3"]


async def test_8_1e_orchestrate() -> None:
    def fn(r: ProviderRequest) -> str:
        t = last(r)
        if t.startswith("Split"):
            return 'Sure!\n```json\n["a", "b"]\n```'
        if t.startswith("Task:"):
            return "FINAL"
        return "did " + t

    r = await patterns.orchestrate("big", ctx(EchoProvider(fn)))
    assert r.text == "FINAL" and r.steps_run == ["plan", "workers x2", "synthesize"]


async def test_8_1e_bad_plan_falls_back_to_one_subtask() -> None:
    def fn(r: ProviderRequest) -> str:
        return "no json here" if last(r).startswith("Split") else "ok"

    r = await patterns.orchestrate("big", ctx(EchoProvider(fn)))
    assert r.steps_run == ["plan", "workers x1", "synthesize"]


async def test_8_1f_pass_first_time() -> None:
    p = FakeProvider([reply("draft"), reply("PASS")])
    r = await patterns.evaluate_optimize("t", ctx(p))
    assert r.text == "draft" and r.steps_run == ["generate", "evaluate"]


async def test_8_1f_revises_then_caps() -> None:
    p = FakeProvider([reply("d0"), reply("fix x"), reply("d1"), reply("fix y"), reply("d2")])
    r = await patterns.evaluate_optimize("t", ctx(p), max_rounds=2)
    assert r.text == "d2"
    assert r.steps_run == ["generate", "evaluate", "revise", "evaluate", "revise"]


def test_8_2a_parse_choice() -> None:
    c = parse_choice('Here: {"workflow": "routing", "reason": "mixed"} done')
    assert c is not None and (c.name, c.reason) == ("routing", "mixed")
    assert parse_choice('{"workflow": "magic"}') is None
    assert parse_choice("nothing") is None
    assert parse_choice("[1]") is None
    c = parse_choice('{"workflow": "direct", "params": {"a": 1}}')
    assert c is not None and c.params == {"a": 1} and c.reason == ""


def test_8_2b_heuristics() -> None:
    assert heuristic_choice("polish this essay").name == "evaluator_optimizer"
    assert heuristic_choice("compare A and B").name == "parallelization"
    assert heuristic_choice("change it across the codebase").name == "orchestrator_workers"
    assert heuristic_choice("do it step by step").name == "prompt_chain"
    c = heuristic_choice("what is 2+2")
    assert c.name == "direct" and c.reason
    assert "compare" in heuristic_choice("compare A and B").reason


async def test_8_2c_select_uses_model() -> None:
    t = Tracer()
    p = FakeProvider([reply('{"workflow": "prompt_chain", "reason": "stages"}')])
    c = await select_workflow("anything", ctx(p, t))
    assert c.name == "prompt_chain"
    assert t.events[0].kind == "workflow" and t.events[0].message == "prompt_chain: stages"


async def test_8_2c_falls_back() -> None:
    p = FakeProvider([reply("garbage")])
    assert (await select_workflow("compare a b", ctx(p))).name == "parallelization"
    assert (await select_workflow("hi", ctx(FakeProvider([])))).name == "direct"  # provider raises
