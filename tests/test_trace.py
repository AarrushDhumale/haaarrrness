from __future__ import annotations

from haaarrr.agent.loop import LoopCallbacks
from haaarrr.trace import TraceEvent, Tracer, tracing_callbacks


def test_6_3a_emit() -> None:
    t = Tracer()
    seen: list[TraceEvent] = []
    t.subscribe(seen.append)
    ev = t.emit("route", "summarize -> local", tier="local")
    assert ev.kind == "route" and ev.depth == 0 and ev.data == {"tier": "local"}
    assert t.events == [ev] and seen == [ev]


def test_6_3b_child_shares_state() -> None:
    root = Tracer()
    seen: list[TraceEvent] = []
    root.subscribe(seen.append)
    kid = root.child()
    ev = kid.emit("spawn", "x")
    assert ev.depth == 1
    assert root.events == [ev] and seen == [ev]
    assert kid.child().emit("info", "y").depth == 2


def test_6_3c_callbacks() -> None:
    t = Tracer()
    base_calls: list[str] = []
    base = LoopCallbacks(on_tool_start=lambda c: base_calls.append(c["name"]))
    cb = tracing_callbacks(t, base)
    call = {"type": "tool_use", "id": "1", "name": "read_file", "input": {"path": "a.py"}}
    assert cb.on_tool_start and cb.on_tool_end
    cb.on_tool_start(call)  # type: ignore[arg-type]
    cb.on_tool_end(call, {"type": "tool_result", "tool_use_id": "1", "content": "1\tx"})  # type: ignore[arg-type]
    assert [e.kind for e in t.events] == ["tool", "result"]
    assert t.events[0].message == "Reading a.py"
    assert t.events[1].message == "Read 1 lines"
    assert base_calls == ["read_file"]
