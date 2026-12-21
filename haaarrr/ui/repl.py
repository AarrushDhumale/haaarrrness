"""repl.py: the interactive terminal loop.   [YOU: 1.6, 2.4e]

Plain `input()` + ANSI colors on purpose. A fancy TUI (Textual / prompt_toolkit)
is stage 5, once the engine underneath works.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from haaarrr.agent.compaction import (
    CompactOptions,
    compact,
    is_context_overflow_error,
    should_compact_budget,
)
from haaarrr.agent.loop import AgentOptions, LoopCallbacks, run_turn
from haaarrr.attachments import AttachmentError, build_user_message
from haaarrr.agents.tree import AgentTree
from haaarrr.budget import Budget
from haaarrr.permissions import PromptAnswer
from haaarrr.routing import Router
from haaarrr.session.store import SessionStore
from haaarrr.types import Message, ToolResultBlock, ToolUseBlock
from haaarrr.ui.commands import SessionState, handle_slash
from haaarrr.workflows.base import WorkflowContext
from haaarrr.workflows.selector import WorkflowChoice, run_workflow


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


class PermissionBridge:
    """Deferred permission callback used when the UI (e.g. TUI) supplies the prompt later."""

    def __init__(self) -> None:
        self.handler: Callable[[ToolUseBlock], Awaitable[PromptAnswer]] | None = None

    async def __call__(self, call: ToolUseBlock) -> PromptAnswer:
        if self.handler is None:
            return "deny"
        return await self.handler(call)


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
    reserve_tokens: int = 16_384
    keep_recent_tokens: int = 20_000
    previous_summary: str | None = None
    router: Router | None = None
    budget: Budget | None = None
    permission_bridge: PermissionBridge | None = None
    agent_tree: AgentTree | None = None
    # Startup warnings. The TUI shows them: stderr is hidden behind its screen.
    notices: list[str] = field(default_factory=list)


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

    previous_callbacks = agent.callbacks
    mid_line = False  # streamed text that has not ended with a newline

    def show_event(event: dict[str, Any]) -> None:
        nonlocal mid_line
        if event["type"] in ("text_delta", "thinking_delta") and event["text"]:
            text = event["text"] if event["type"] == "text_delta" else c.dim(event["text"])
            print(text, end="", flush=True)
            mid_line = not event["text"].endswith("\n")
        if previous_callbacks is not None and previous_callbacks.on_event is not None:
            previous_callbacks.on_event(event)

    def show_tool_start(call: ToolUseBlock) -> None:
        nonlocal mid_line
        if mid_line:
            print()
            mid_line = False
        print(c.cyan("· ") + format_tool_call(call))
        if previous_callbacks is not None and previous_callbacks.on_tool_start is not None:
            previous_callbacks.on_tool_start(call)

    def show_tool_end(call: ToolUseBlock, result: ToolResultBlock) -> None:
        content = str(result.get("content", ""))
        first = content.splitlines()[0] if content else ""
        if len(first) > 100:
            first = first[:100] + "…"
        colour = c.red if result.get("is_error") else c.dim
        print(colour("  " + first))
        if previous_callbacks is not None and previous_callbacks.on_tool_end is not None:
            previous_callbacks.on_tool_end(call, result)

    agent.callbacks = LoopCallbacks(
        on_event=show_event,
        on_tool_start=show_tool_start,
        on_tool_end=show_tool_end,
        on_message=previous_callbacks.on_message if previous_callbacks is not None else None,
    )

    async def run_compaction(force: bool) -> None:
        if not force and not should_compact_budget(opts.history, opts.context_window, opts.reserve_tokens):
            return
        before = len(opts.history)
        if agent.hooks is not None:
            pre = await agent.hooks.run(
                "PreCompact",
                {"message_count": before, "force": force},
                cwd=agent.ctx.cwd,
            )
            if pre.blocked:
                print(c.red(f"compaction blocked by hook: {pre.reason}"))
                return
        try:
            compaction_model = (
                opts.router.route("compaction").model if opts.router is not None else agent.model
            )
            result = await compact(
                opts.history,
                CompactOptions(
                    provider=agent.provider,
                    model=compaction_model,
                    tools=agent.tools.specs(),
                    reserve_tokens=opts.reserve_tokens,
                    keep_recent_tokens=opts.keep_recent_tokens,
                    use_token_budget=True,
                    previous_summary=opts.previous_summary,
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
        opts.previous_summary = result.summary
        if opts.store is not None and opts.session_id is not None:
            opts.store.append_compaction(opts.session_id, result.summary, result.messages)
        if agent.hooks is not None:
            await agent.hooks.run(
                "PostCompact",
                {
                    "summary": result.summary,
                    "message_count": len(result.messages),
                    "read_files": result.read_files,
                    "modified_files": result.modified_files,
                },
                cwd=agent.ctx.cwd,
            )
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
        if opts.state is not None and opts.state.checkpoints.git is not None:
            opts.state.checkpoints.snapshot_all(f"before turn: {line[:60]}")
        if agent.hooks is not None:
            submitted = await agent.hooks.run(
                "UserPromptSubmit", {"prompt": line}, cwd=agent.ctx.cwd
            )
            if submitted.blocked:
                print(c.red(f"prompt blocked by hook: {submitted.reason}"))
                continue

        pending = list(opts.state.pending_attachments) if opts.state is not None else []
        if pending and opts.state is not None:
            try:
                turn_input: Message | str = build_user_message(line, pending, agent.ctx.cwd)
            except AttachmentError as e:
                print(c.red(f"attachment error: {e}"))
                continue
            opts.state.pending_attachments.clear()
        else:
            turn_input = line

        if opts.state is not None and opts.state.pending_skill:
            skill = opts.state.skills.get(opts.state.pending_skill)
            if skill is not None:
                original_line = line
                line = f"# Skill: {skill.name}\n\n{skill.body}\n\n{line}"
                if isinstance(turn_input, str):
                    turn_input = line
                else:
                    content = turn_input["content"]
                    if (
                        content
                        and content[-1]["type"] == "text"
                        and content[-1]["text"] == original_line
                    ):
                        content[-1] = {"type": "text", "text": line}
                    else:
                        content.append({"type": "text", "text": line})
            opts.state.pending_skill = None

        if opts.state is not None and opts.state.workflow not in (None, "direct"):
            workflow_name = opts.state.workflow
            try:
                wf_result = await run_workflow(
                    WorkflowChoice(workflow_name, "forced by /workflow"),
                    line,
                    WorkflowContext(
                        provider=agent.provider,
                        model=agent.model,
                        system=agent.system,
                        max_tokens=agent.max_tokens,
                    ),
                )
            except Exception as e:
                print(c.red(f"error: {e}"))
                continue
            print(wf_result.text)
            print()
            footer = [f"{wf_result.usage.input_tokens} in", f"{wf_result.usage.output_tokens} out"]
            if wf_result.usage.cache_read_tokens:
                footer.insert(1, f"{wf_result.usage.cache_read_tokens} cached")
            if wf_result.usage.cost_usd is not None:
                footer.append(f"${wf_result.usage.cost_usd:.4f}")
            print(c.dim(" · ".join(footer)))
            if opts.budget is not None:
                opts.budget.add(wf_result.usage)
                print(c.dim("Budget: " + opts.budget.status_line()))
                reason = opts.budget.exceeded()
                if reason:
                    print(c.red(reason))
                    break
            continue

        async def execute_turn(message: Message | str) -> Any:
            signal = asyncio.Event()
            agent.signal = signal
            agent.ctx.signal = signal
            turn = asyncio.create_task(run_turn(opts.history, message, agent))
            try:
                return await turn
            except KeyboardInterrupt:
                signal.set()
                print(c.dim("\n[interrupting…]"))
                try:
                    return await turn
                except KeyboardInterrupt:
                    turn.cancel()
                    print(c.dim("[cancelled]"))
                    return None
            finally:
                agent.signal = None
                agent.ctx.signal = None

        try:
            result = await execute_turn(turn_input)
        except Exception as e:
            print(c.red(f"error: {e}"))
            continue
        if result is not None and result.stop_reason == "error" and is_context_overflow_error(result.error):
            retry_message: Message | str = turn_input
            if opts.history and opts.history[-1]["role"] == "user":
                last_entry = opts.history[-1]
                if not any(block["type"] == "tool_result" for block in last_entry["content"]):
                    retry_message = opts.history.pop()
            print(c.dim("Context overflow — compacting and retrying…"))
            await run_compaction(force=True)
            try:
                result = await execute_turn(retry_message)
            except Exception as e:
                print(c.red(f"error: {e}"))
                continue
        if result is None:
            continue

        print()
        if result.error:
            print(c.red(f"error: {result.error}"))
        footer = [f"{result.usage.input_tokens} in", f"{result.usage.output_tokens} out"]
        if result.usage.cache_read_tokens:
            footer.insert(1, f"{result.usage.cache_read_tokens} cached")
        if result.usage.cost_usd is not None:
            footer.append(f"${result.usage.cost_usd:.4f}")
        print(c.dim(" · ".join(footer)))
        if opts.budget is not None:
            opts.budget.add(result.usage)
            print(c.dim("Budget: " + opts.budget.status_line()))
            reason = opts.budget.exceeded()
            if reason:
                print(c.red(reason))
                break
