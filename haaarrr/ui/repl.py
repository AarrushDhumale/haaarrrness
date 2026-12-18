"""repl.py: the interactive terminal loop.   [YOU: 1.6, 2.4e]

Plain `input()` + ANSI colors on purpose. A fancy TUI (Textual / prompt_toolkit)
is stage 5, once the engine underneath works.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from haaarrr.agent.compaction import CompactOptions, compact, should_compact
from haaarrr.agent.loop import AgentOptions, LoopCallbacks, run_turn
from haaarrr.permissions import PromptAnswer
from haaarrr.session.store import SessionStore
from haaarrr.types import Message, ToolResultBlock, ToolUseBlock
from haaarrr.ui.commands import SessionState, handle_slash


class c:
    """ANSI color helpers. [GIVEN]"""

    @staticmethod
    def dim(s: str) -> str:
        return f"\x1b[2m{s}\x1b[0m"

    @staticmethod
    def bold(s: str) -> str:
        return f"\x1b[1m{s}\x1b[0m"

    @staticmethod
    def red(s: str) -> str:
        return f"\x1b[31m{s}\x1b[0m"

    @staticmethod
    def green(s: str) -> str:
        return f"\x1b[32m{s}\x1b[0m"

    @staticmethod
    def cyan(s: str) -> str:
        return f"\x1b[36m{s}\x1b[0m"

    @staticmethod
    def yellow(s: str) -> str:
        return f"\x1b[33m{s}\x1b[0m"


def format_tool_call(call: ToolUseBlock) -> str:
    """One-line summary of a tool call for display. [GIVEN]"""
    args = call["input"]
    main = args.get("command") or args.get("path") or args.get("pattern")
    summary = str(main) if main else json.dumps(args)
    first = summary.splitlines()[0] if summary else ""
    if len(first) > 100:
        first = first[:100] + "…"
    return f"{c.cyan(call['name'])} {c.dim(first)}"


# TODO(2.4e): Ask the user whether to allow a tool call. Returns a PromptAnswer.
# HINT: print format_tool_call(call), then read the answer with
#       `await asyncio.to_thread(input, "Allow? [y]es / [a]lways / [n]o: ")`
#       (input() blocks: to_thread keeps the event loop alive).
# HINT: "y" -> "once", "a" -> "always", anything else -> "deny". Lowercase + strip first.
# GOTCHA: EOFError (Ctrl-D) -> treat as "deny".
async def ask_permission(call: ToolUseBlock) -> PromptAnswer:
    print(format_tool_call(call))
    try:
        answer = await asyncio.to_thread(input, "Allow? [y]es / [a]lways / [n]o: ")
    except EOFError:
        return "deny"
    choice = answer.strip().lower()
    if choice in ("y", "yes"):
        return "once"
    if choice in ("a", "always"):
        return "always"
    return "deny"


@dataclass
class ReplOptions:
    agent: AgentOptions
    history: list[Message]
    model: str
    # Present when sessions are enabled (4.1). Used to persist compactions.
    store: SessionStore | None = None
    session_id: str | None = None
    # Compaction hook (4.2): returns True if the history was compacted. Optional.
    context_window: int = 200_000
    # Stage 5+: mode, permission level, checkpoints. When set, lines starting with "/" go to handle_slash first.
    state: SessionState | None = None


# TODO(1.6): The REPL.
# HINT: loop forever:
#         try: line = (await asyncio.to_thread(input, "> ")).strip()
#         except EOFError: break
#         empty -> continue
#         "/exit" or "/quit" -> break
#         "/clear" -> opts.history.clear(); print a note; continue
#         stage 5+: if opts.state: msg = handle_slash(line, opts.state); if msg is not None: print it, continue
#         "/compact" -> (stage 4.2) call compact() and replace history in place
#         otherwise: run_turn(opts.history, line, agent_options)
# HINT: Stream output with the loop callbacks (LoopCallbacks):
#         on_event: "text_delta" -> print(ev["text"], end="", flush=True)
#                   "thinking_delta" -> print dim text
#         on_tool_start -> print(format_tool_call(call))
#         on_tool_end -> print a short dim preview of the result (first line, red if is_error)
# HINT: Ctrl-C: create a fresh asyncio.Event per turn and pass it as `signal` (make a copy of
#       AgentOptions with dataclasses.replace). Catch KeyboardInterrupt around the turn and set the
#       event: the loop returns "aborted" and the REPL goes back to the prompt.
#       (Also set ctx.signal so bash can kill its child.)
# HINT: After each turn print a dim footer like "1.2k in (1.0k cached) · 30 out · $0.0041"
#       (omit the cached/cost parts when zero/None).
# GOTCHA: An exception inside a turn must not kill the REPL: catch, print in red, continue.
# TEST: by hand: `python -m haaarrr`, then "what files are in this project?"
async def start_repl(opts: ReplOptions) -> None:
    agent = opts.agent

    def show_event(event: dict[str, Any]) -> None:
        if event["type"] == "text_delta":
            print(event["text"], end="", flush=True)
        elif event["type"] == "thinking_delta":
            print(c.dim(event["text"]), end="", flush=True)

    def show_tool_start(call: ToolUseBlock) -> None:
        print(c.cyan("· ") + format_tool_call(call))

    def show_tool_end(call: ToolUseBlock, result: ToolResultBlock) -> None:
        content = str(result.get("content", ""))
        first = content.splitlines()[0] if content else ""
        if len(first) > 100:
            first = first[:100] + "…"
        colour = c.red if result.get("is_error") else c.dim
        print(colour("  " + first))

    previous_callbacks = agent.callbacks
    agent.callbacks = LoopCallbacks(
        on_event=show_event,
        on_tool_start=show_tool_start,
        on_tool_end=show_tool_end,
        on_message=previous_callbacks.on_message if previous_callbacks is not None else None,
    )

    async def run_compaction(force: bool) -> None:
        if not force and not should_compact(opts.history, opts.context_window):
            return
        before = len(opts.history)
        try:
            result = await compact(
                opts.history,
                CompactOptions(
                    provider=agent.provider,
                    model=agent.model,
                    tools=agent.tools.specs(),
                ),
            )
        except Exception as e:
            print(c.red(f"compaction error: {e}"))
            return
        if result is None:
            if force:
                print(c.dim("Nothing to compact."))
            return
        opts.history[:] = result.messages
        if opts.store is not None and opts.session_id is not None:
            opts.store.append_compaction(opts.session_id, result.summary, result.messages)
        print(c.dim(f"Compacted {before} messages into {len(result.messages)}."))

    while True:
        try:
            line = (await asyncio.to_thread(input, "> ")).strip()
        except EOFError:
            print()
            break
        if not line:
            continue
        if line in ("/exit", "/quit"):
            break
        if line == "/clear":
            opts.history.clear()
            print(c.dim("History cleared."))
            continue
        if line == "/compact":
            await run_compaction(force=True)
            continue
        if opts.state is not None:
            message = handle_slash(line, opts.state)
            if message is not None:
                print(message)
                continue

        await run_compaction(force=False)
        signal = asyncio.Event()
        agent.signal = signal
        agent.ctx.signal = signal
        turn = asyncio.create_task(run_turn(opts.history, line, agent))
        try:
            result = await turn
        except KeyboardInterrupt:
            signal.set()
            print(c.dim("\n[interrupting…]"))
            try:
                result = await turn
            except KeyboardInterrupt:
                turn.cancel()
                print(c.dim("[cancelled]"))
                continue
        except Exception as e:
            print(c.red(f"error: {e}"))
            continue
        finally:
            agent.signal = None
            agent.ctx.signal = None

        print()
        if result.error:
            print(c.red(f"error: {result.error}"))
        footer = [f"{result.usage.input_tokens} in", f"{result.usage.output_tokens} out"]
        if result.usage.cache_read_tokens:
            footer.insert(1, f"{result.usage.cache_read_tokens} cached")
        if result.usage.cost_usd is not None:
            footer.append(f"${result.usage.cost_usd:.4f}")
        print(c.dim(" · ".join(footer)))
