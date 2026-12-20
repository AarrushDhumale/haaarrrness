"""loop.py: THE agent loop. The heart of every harness.        [YOU: 1.3, 2.5]

  user msg -> model -> assistant msg -+- no tool calls -> done
                ^                     |
                +-- tool_result msg <-+- tool calls -> run tools

It really is just a while loop. Everything else in a harness (permissions,
compaction, sub-agents, UI) hangs off this function.

READ: ampcode.com/how-to-build-an-agent          (the whole thing, ~20 min)
      github.com/SWE-agent/mini-swe-agent         (agents/default.py: ~100 lines of Python)
COMPARE (after yours works):
      pi-mono/packages/agent/src/agent-loop.ts
      opencode/packages/opencode/src/session/  (search for the processor / loop)
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from haaarrr.hooks import HookManager
from haaarrr.providers.provider import Provider, ProviderRequest, StreamEvent
from haaarrr.tools.tool import ToolContext, ToolRegistry
from haaarrr.types import ContentBlock, Message, StopReason, ToolResultBlock, ToolUseBlock, Usage, tool_uses, user_text


class PermissionGate(Protocol):
    """Anything that can approve/deny a tool call. See permissions.py (2.4)."""

    async def check(self, call: ToolUseBlock) -> bool: ...


@dataclass
class LoopCallbacks:
    # Every streamed event, for the UI to render text as it arrives.
    on_event: Callable[[StreamEvent], None] | None = None
    on_tool_start: Callable[[ToolUseBlock], None] | None = None
    on_tool_end: Callable[[ToolUseBlock, ToolResultBlock], None] | None = None
    # Called for EVERY message appended to history (user, assistant, tool results).
    # The session store (4.1) hooks in here to persist the conversation.
    # May be a plain function or an async one: `await` the result if it is awaitable.
    on_message: Callable[[Message], Awaitable[None] | None] | None = None


@dataclass
class AgentOptions:
    provider: Provider
    model: str
    system: str
    tools: ToolRegistry
    ctx: ToolContext
    max_tokens: int = 16000
    effort: str | None = None
    # Safety cap on model calls per turn.
    max_iterations: int = 50
    permissions: PermissionGate | None = None
    # Set this event to abort the turn (Ctrl-C).
    signal: asyncio.Event | None = None
    callbacks: LoopCallbacks | None = None
    hooks: HookManager | None = None


@dataclass
class TurnResult:
    stop_reason: StopReason
    usage: Usage = field(default_factory=Usage)
    # Number of model calls made this turn.
    iterations: int = 0
    error: str | None = None


# TODO(1.3a): Execute ONE tool call and ALWAYS return a ToolResultBlock.
#
# The golden rule: never raise out of here. Every failure becomes a
# tool_result with "is_error": True, because the model can read the error
# message and fix its mistake on the next step. That self-correction is
# most of what makes agents work.
#
# HINT: Order of checks:
#   1. tool not in registry   -> error "Unknown tool: X. Available tools: a, b, c"
#   2. "_parse_error" in input -> error "Invalid JSON in tool input: ..." (from 1.2c)
#   3. a `required` schema field missing from input -> error naming the field
#   4. opts.permissions is not None and not await opts.permissions.check(call)
#                              -> error "Permission denied by user."
#   5. try: content = await tool.execute(call["input"], opts.ctx)
#      except Exception as e: error with str(e)
# HINT: tool_use_id must equal call["id"]: that's how the model matches results to calls.
# HINT: Build success results WITHOUT an is_error key at all (the tests compare whole dicts):
#       {"type": "tool_result", "tool_use_id": call["id"], "content": content}
# TEST: pytest -k "1.3a"
async def execute_tool_call(call: ToolUseBlock, opts: AgentOptions) -> ToolResultBlock:
    def failure(message: str) -> ToolResultBlock:
        return {"type": "tool_result", "tool_use_id": call["id"], "content": message, "is_error": True}

    tool = opts.tools.get(call["name"])
    if tool is None:
        available = ", ".join(opts.tools.names())
        return failure(f"Unknown tool: {call['name']}. Available tools: {available}")

    tool_input = call["input"]
    if "_parse_error" in tool_input:
        return failure(f"Invalid JSON in tool input: {tool_input['_parse_error']}")

    required = tool.input_schema.get("required") or []
    missing = [field for field in required if field not in tool_input]
    if missing:
        return failure(f"Missing required field: {missing[0]}")

    if opts.permissions is not None and not await opts.permissions.check(call):
        return failure("Permission denied by user.")

    effective_input = tool_input
    if opts.hooks is not None:
        pre = await opts.hooks.run(
            "PreToolUse",
            {"tool": call["name"], "input": tool_input},
            match=call["name"],
            cwd=opts.ctx.cwd,
        )
        if pre.blocked or pre.decision == "deny":
            return failure(f"Hook blocked tool call: {pre.reason or 'denied'}")
        if pre.updated_input is not None:
            effective_input = pre.updated_input
            required_after = [field for field in required if field not in effective_input]
            if required_after:
                return failure(f"Missing required field: {required_after[0]}")

    try:
        content = await tool.execute(effective_input, opts.ctx)
    except Exception as e:
        return failure(str(e))

    if opts.hooks is not None:
        post = await opts.hooks.run(
            "PostToolUse",
            {"tool": call["name"], "input": effective_input, "result": content, "is_error": False},
            match=call["name"],
            cwd=opts.ctx.cwd,
        )
        if post.blocked or post.decision == "deny":
            return failure(f"PostToolUse hook blocked result: {post.reason or 'denied'}")

    return {"type": "tool_result", "tool_use_id": call["id"], "content": content}


# TODO(1.3b): Run one user turn to completion. MUTATES `history` (appends to it).
#
# HINT: Pseudocode:
#   push user message (str -> user_text(), see types.py); notify on_message
#   for i in 1..max_iterations:
#     if aborted (signal is not None and signal.is_set()) -> return "aborted"
#     async for ev in provider.stream(ProviderRequest(model=..., system=..., messages=history,
#                                     tools=tools.specs(), max_tokens=..., effort=..., signal=...)):
#       forward every event to callbacks.on_event
#       on "error"        -> return TurnResult("aborted" if signal set else "error", ..., error=...)
#       on "message_done" -> keep message, stop_reason, add usage to the running total
#                              (tokens, and cost_usd when the provider reports it)
#     push the assistant message; notify on_message
#     calls = tool_uses(message)
#     if no calls -> return TurnResult(<the model's stop reason>, ...)
#     results = for each call: on_tool_start -> execute_tool_call -> on_tool_end
#     push ONE user message containing ALL results; notify on_message
#   return "max_iterations"
#
# HINT: Await on_message if it returns an awaitable (it may write to disk):
#           r = cb(msg); if inspect.isawaitable(r): await r
# GOTCHA: ALL tool_results for one assistant message go in ONE user message,
#         in the same order as the calls. Splitting them up confuses the model
#         and teaches it to stop making parallel calls.
# GOTCHA: The API REJECTS a history where an assistant tool_use has no matching
#         tool_result. So when aborted while tools are pending (2.5), you must
#         still push results (e.g. is_error "Interrupted by user.") for every
#         call that didn't run, before returning "aborted".
# GOTCHA: stop_reason "refusal" or "max_tokens" with tool calls present: don't
#         run the tools (input may be truncated). Return that stop_reason.
# GOTCHA: `usage` must be a NEW Usage per turn. Don't mutate a shared default.
#
# TODO(2.5): Interrupts. The UI creates an asyncio.Event per turn and passes
#            it as `signal`. Check `signal.is_set()` before each model call and before
#            each tool call. (Tools also get it via ctx.signal: bash should kill
#            its child process.)
#
# LATER (2.x): run read-only tools concurrently with asyncio.gather; keep writers sequential.
# TEST: pytest tests/test_loop.py
async def run_turn(history: list[Message], user_input: str | Message, opts: AgentOptions) -> TurnResult:
    callbacks = opts.callbacks

    async def notify(message: Message) -> None:
        if callbacks is not None and callbacks.on_message is not None:
            result = callbacks.on_message(message)
            if inspect.isawaitable(result):
                await result

    def aborted() -> bool:
        return opts.signal is not None and opts.signal.is_set()

    message = user_text(user_input) if isinstance(user_input, str) else user_input
    history.append(message)
    await notify(message)

    usage = Usage()
    iterations = 0

    for iteration in range(1, opts.max_iterations + 1):
        if aborted():
            return TurnResult("aborted", usage, iterations)

        from haaarrr.agent.context import dedupe_reads, trim_stale_results

        request = ProviderRequest(
            model=opts.model,
            system=opts.system,
            messages=trim_stale_results(dedupe_reads(history)),
            tools=opts.tools.specs(),
            max_tokens=opts.max_tokens,
            effort=opts.effort,
            signal=opts.signal,
        )

        reply: Message | None = None
        stop: StopReason = "end_turn"
        async for event in opts.provider.stream(request):
            if callbacks is not None and callbacks.on_event is not None:
                callbacks.on_event(event)
            kind = event["type"]
            if kind == "error":
                return TurnResult("aborted" if aborted() else "error", usage, iterations, error=event["error"])
            if kind == "message_done":
                reply = event["message"]
                stop = event["stop_reason"]
                chunk_usage: Usage = event["usage"]
                usage.input_tokens += chunk_usage.input_tokens
                usage.output_tokens += chunk_usage.output_tokens
                if chunk_usage.cache_read_tokens is not None:
                    usage.cache_read_tokens = (usage.cache_read_tokens or 0) + chunk_usage.cache_read_tokens
                if chunk_usage.cache_write_tokens is not None:
                    usage.cache_write_tokens = (usage.cache_write_tokens or 0) + chunk_usage.cache_write_tokens
                if chunk_usage.cost_usd is not None:
                    usage.cost_usd = (usage.cost_usd or 0.0) + chunk_usage.cost_usd

        iterations = iteration
        if reply is None:
            return TurnResult("error", usage, iterations, error="Provider stream ended without a message")

        history.append(reply)
        await notify(reply)

        calls = tool_uses(reply)
        if not calls:
            return TurnResult(stop, usage, iterations)
        if stop in ("refusal", "max_tokens"):
            return TurnResult(stop, usage, iterations)

        from haaarrr.agent.parallel import batch_calls

        results: list[ContentBlock] = []
        processed = 0
        for batch in batch_calls(calls, opts):
            if aborted():
                for pending in calls[processed:]:
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": pending["id"],
                            "content": "Interrupted by user.",
                            "is_error": True,
                        }
                    )
                history.append({"role": "user", "content": results})
                await notify(history[-1])
                return TurnResult("aborted", usage, iterations)

            for call in batch:
                if callbacks is not None and callbacks.on_tool_start is not None:
                    callbacks.on_tool_start(call)
            if len(batch) == 1:
                batch_results: list[ToolResultBlock] = [await execute_tool_call(batch[0], opts)]
            else:
                batch_results = list(
                    await asyncio.gather(*(execute_tool_call(call, opts) for call in batch))
                )
            for call, result in zip(batch, batch_results):
                if callbacks is not None and callbacks.on_tool_end is not None:
                    callbacks.on_tool_end(call, result)
            results.extend(batch_results)
            processed += len(batch)

        history.append({"role": "user", "content": results})
        await notify(history[-1])

    return TurnResult("max_iterations", usage, iterations)
