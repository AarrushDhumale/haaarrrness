from __future__ import annotations

import httpx

from haaarrr.providers.provider import ProviderRequest
from haaarrr.routing import Router, RoutedProvider, check_local_health, classify_task, escalation_reason
from haaarrr.trace import Tracer
from haaarrr.types import Usage
from tests.helpers import FakeProvider, Scripted, collect, reply


def client(status: int | None) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if status is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(status, json={"data": []})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_7_1_health() -> None:
    assert await check_local_health("http://x/v1", client(200)) is True
    assert await check_local_health("http://x/v1", client(500)) is False
    assert await check_local_health("http://x/v1", client(None)) is False


def test_7_2a_classify() -> None:
    assert classify_task("what is a list?") == "easy"
    assert classify_task("please debug this") == "hard"
    assert classify_task("rename x", needs_edit=True) == "hard"
    assert classify_task("a" * 500) == "hard"


def test_7_2b_route() -> None:
    r = Router(remote_model="big", local_model="small")
    d = r.route("summarize")
    assert (d.tier, d.model, d.reason) == ("local", "small", "summarize is a cheap step")
    d = r.route("chat", "what is a list?")
    assert (d.tier, d.reason) == ("local", "easy task: local model is enough")
    d = r.route("code", "anything")
    assert (d.tier, d.model, d.reason) == ("remote", "big", "hard task: needs the stronger model")
    assert r.route("chat", "fix this bug").tier == "remote"


def test_7_2b_no_local() -> None:
    d = Router(remote_model="big").route("summarize")
    assert (d.tier, d.model, d.reason) == ("remote", "big", "local model unavailable")
    d = Router(remote_model="big", local_model="s", local_available=False).route("title")
    assert d.tier == "remote"


def done(content: list[dict[str, object]]) -> list[dict[str, object]]:
    return [{"type": "message_done", "message": {"role": "assistant", "content": content}, "stop_reason": "end_turn", "usage": Usage()}]


def test_7_3a_escalation_reason() -> None:
    assert escalation_reason([{"type": "error", "error": "boom"}]) == "local error: boom"
    bad = done([{"type": "tool_use", "id": "1", "name": "bash", "input": {"_parse_error": "x"}}])
    assert escalation_reason(bad) == "local model produced invalid tool JSON"
    assert escalation_reason(done([{"type": "text", "text": "ok"}])) is None


def req(model: str) -> ProviderRequest:
    return ProviderRequest(model=model, system="s", messages=[], tools=[], max_tokens=10)


async def test_7_3b_local_success() -> None:
    local, remote = FakeProvider([reply("L", Usage(input_tokens=3, output_tokens=1))]), FakeProvider([])
    p = RoutedProvider(Router("big", "small"), local, remote)
    evs = await collect(p.stream(req("small")))
    assert evs[-1]["type"] == "message_done"
    assert remote.requests == []
    assert p.usage_by_tier["local"].input_tokens == 3 and p.usage_by_tier["remote"].input_tokens == 0


async def test_7_3b_escalates_on_error() -> None:
    local = FakeProvider([Scripted(error="500: down")])
    remote = FakeProvider([reply("R", Usage(input_tokens=7, output_tokens=2, cost_usd=0.01))])
    tracer = Tracer()
    p = RoutedProvider(Router("big", "small"), local, remote, tracer)
    evs = await collect(p.stream(req("small")))
    assert [e["type"] for e in evs if e["type"] == "error"] == []
    assert remote.requests[0].model == "big"
    assert p.usage_by_tier["remote"].cost_usd == 0.01
    assert "escalating to remote" in tracer.events[0].message


async def test_7_3b_remote_goes_straight() -> None:
    local, remote = FakeProvider([]), FakeProvider([reply("R")])
    p = RoutedProvider(Router("big", "small"), local, remote)
    await collect(p.stream(req("big")))
    assert local.requests == [] and len(remote.requests) == 1
