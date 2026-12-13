"""repl.py: the interactive terminal loop.   [YOU: 1.6, 2.4e]

Plain `input()` + ANSI colors on purpose. A fancy TUI (Textual / prompt_toolkit)
is stage 5, once the engine underneath works.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from haaarrr.agent.loop import AgentOptions
from haaarrr.permissions import PromptAnswer
from haaarrr.session.store import SessionStore
from haaarrr.types import Message, ToolUseBlock
from haaarrr.ui.commands import SessionState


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
    raise NotImplementedError("TODO(2.4e): ask_permission")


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
    raise NotImplementedError("TODO(1.6): start_repl")
