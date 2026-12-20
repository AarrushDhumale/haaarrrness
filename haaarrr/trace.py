"""trace.py: one event stream that every display reads from.   [YOU: 6.3]

The router, workflow selector, spawner and loop all make DECISIONS. A
decision nobody can see is a black box. Each one emits a TraceEvent with a
human-readable reason; the UI (flow charts, status line, --explain) only
ever reads this stream. Add a new display later without touching the engine.

COMPARE: OpenTelemetry spans (same idea, heavier); Claude Code's hooks events.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from haaarrr.agent.loop import LoopCallbacks
from haaarrr.explain import describe_tool_call, summarize_result
from haaarrr.types import ToolResultBlock, ToolUseBlock

TraceKind = Literal["route", "workflow", "spawn", "tool", "result", "compaction", "info"]


@dataclass
class TraceEvent:
    kind: TraceKind
    message: str
    # Nesting level: 0 = main agent, 1 = a subagent, ...
    depth: int = 0
    data: dict[str, Any] = field(default_factory=dict)


class Tracer:
    def __init__(self, depth: int = 0) -> None:
        self.depth = depth
        # Shared (by reference) with child tracers so the root sees everything.
        self.events: list[TraceEvent] = []
        self.subscribers: list[Callable[[TraceEvent], None]] = []

    def subscribe(self, fn: Callable[[TraceEvent], None]) -> None:
        self.subscribers.append(fn)

    # TODO(6.3a): Record an event and tell the subscribers.
    # HINT: build TraceEvent(kind, message, depth=self.depth, data=data), append to self.events,
    #       call every subscriber with it, return the event.
    def emit(self, kind: TraceKind, message: str, **data: Any) -> TraceEvent:
        event = TraceEvent(kind=kind, message=message, depth=self.depth, data=dict(data))
        self.events.append(event)
        for subscriber in self.subscribers:
            subscriber(event)
        return event

    def child(self) -> "Tracer":
        child = Tracer(depth=self.depth + 1)
        child.events = self.events
        child.subscribers = self.subscribers
        return child


def tracing_callbacks(tracer: Tracer, base: LoopCallbacks | None = None) -> LoopCallbacks:
    def on_tool_start(call: ToolUseBlock) -> None:
        if base is not None and base.on_tool_start is not None:
            base.on_tool_start(call)
        tracer.emit("tool", describe_tool_call(call), tool=call["name"])

    def on_tool_end(call: ToolUseBlock, result: ToolResultBlock) -> None:
        if base is not None and base.on_tool_end is not None:
            base.on_tool_end(call, result)
        tracer.emit(
            "result",
            summarize_result(call, result),
            tool=call["name"],
            is_error=bool(result.get("is_error")),
        )

    return LoopCallbacks(
        on_event=base.on_event if base is not None else None,
        on_tool_start=on_tool_start,
        on_tool_end=on_tool_end,
        on_message=base.on_message if base is not None else None,
    )
