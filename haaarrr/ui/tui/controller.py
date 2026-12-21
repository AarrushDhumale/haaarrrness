"""controller.py: shared turn/session/compaction/budget logic for the TUI.

The plain REPL and the TUI share the same ReplOptions and engine; this
controller keeps the TUI free of printing/input and returns structured
outcomes for widgets to render. It is also the single source of slash-command
dispatch and activity tracking for the TUI.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from haaarrr.agent.compaction import (
    CompactOptions,
    compact,
    is_context_overflow_error,
    should_compact_budget,
)
from haaarrr.agent.loop import AgentOptions, TurnResult, run_turn
from haaarrr.attachments import AttachmentError, build_user_message
from haaarrr.budget import Budget
from haaarrr.routing import Router
from haaarrr.session.store import SessionStore
from haaarrr.types import Message, ToolUseBlock, Usage
from haaarrr.ui.commands import SessionState, handle_slash
from haaarrr.ui.repl import ReplOptions
from haaarrr.workflows.base import WorkflowContext
from haaarrr.workflows.selector import WorkflowChoice, run_workflow


@dataclass
class TurnOutcome:
    result: TurnResult | None = None
    workflow_text: str | None = None
    workflow_steps: list[str] = field(default_factory=list)
    notice: str | None = None
    error: str | None = None
    budget_exceeded: str | None = None


@dataclass
class SlashOutcome:
    message: str | None = None
    action: str | None = None
    value: str | None = None
    error: bool = False


@dataclass
class ActivityState:
    active_tools: dict[str, str] = field(default_factory=dict)
    tool_counts: dict[str, int] = field(default_factory=dict)
    skills_used: list[str] = field(default_factory=list)

    def tool_started(self, call: ToolUseBlock) -> None:
        call_id = call["id"]
        name = call["name"]
        self.active_tools[call_id] = name
        self.tool_counts[name] = self.tool_counts.get(name, 0) + 1
        if name == "use_skill":
            skill_name = call["input"].get("name")
            if isinstance(skill_name, str) and skill_name:
                self.record_skill(skill_name)

    def tool_finished(self, call: ToolUseBlock) -> None:
        self.active_tools.pop(call["id"], None)

    def record_skill(self, name: str | None) -> None:
        if name:
            self.skills_used.append(name)


class TuiController:
    def __init__(self, opts: ReplOptions) -> None:
        self.opts = opts
        self.agent: AgentOptions = opts.agent
        self.history: list[Message] = opts.history
        self.state: SessionState | None = opts.state
        self.store: SessionStore | None = opts.store
        self.session_id: str | None = opts.session_id
        self.router: Router | None = opts.router
        self.budget: Budget | None = opts.budget
        self.context_window: int = opts.context_window
        self.reserve_tokens: int = opts.reserve_tokens
        self.keep_recent_tokens: int = opts.keep_recent_tokens
        self.previous_summary: str | None = opts.previous_summary
        self.current_signal: asyncio.Event | None = None
        self.last_prompt = ""
        self.running = False
        self.total_usage = Usage()
        self.activity = ActivityState()
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, listener: Callable[[], None]) -> None:
        self._listeners.append(listener)

    def notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    def abort(self) -> None:
        if self.current_signal is not None:
            self.current_signal.set()

    @property
    def busy(self) -> bool:
        return self.running or self.current_signal is not None

    def tool_started(self, call: ToolUseBlock) -> None:
        self.activity.tool_started(call)
        self.notify()

    def tool_finished(self, call: ToolUseBlock) -> None:
        self.activity.tool_finished(call)
        self.notify()

    def record_skill(self, name: str | None) -> None:
        self.activity.record_skill(name)
        self.notify()

    def clear_active_tools(self) -> None:
        self.activity.active_tools.clear()
        self.notify()

    def _record_usage(self, usage: Usage) -> None:
        self.total_usage.input_tokens += usage.input_tokens
        self.total_usage.output_tokens += usage.output_tokens
        if usage.cache_read_tokens is not None:
            self.total_usage.cache_read_tokens = (
                self.total_usage.cache_read_tokens or 0
            ) + usage.cache_read_tokens
        if usage.cache_write_tokens is not None:
            self.total_usage.cache_write_tokens = (
                self.total_usage.cache_write_tokens or 0
            ) + usage.cache_write_tokens
        if usage.cost_usd is not None:
            self.total_usage.cost_usd = (self.total_usage.cost_usd or 0.0) + usage.cost_usd
        if self.budget is not None:
            self.budget.add(usage)
        self.notify()

    async def run_compaction(self, force: bool) -> str | None:
        if not force and not should_compact_budget(
            self.history, self.context_window, self.reserve_tokens
        ):
            return None
        before = len(self.history)
        if self.agent.hooks is not None:
            pre = await self.agent.hooks.run(
                "PreCompact",
                {"message_count": before, "force": force},
                cwd=self.agent.ctx.cwd,
            )
            if pre.blocked:
                return f"compaction blocked by hook: {pre.reason}"
        try:
            compaction_model = (
                self.router.route("compaction").model
                if self.router is not None
                else self.agent.model
            )
            result = await compact(
                self.history,
                CompactOptions(
                    provider=self.agent.provider,
                    model=compaction_model,
                    tools=self.agent.tools.specs(),
                    reserve_tokens=self.reserve_tokens,
                    keep_recent_tokens=self.keep_recent_tokens,
                    use_token_budget=True,
                    previous_summary=self.previous_summary,
                ),
            )
        except Exception as e:
            return f"compaction error: {e}"
        if result is None:
            return "Nothing to compact." if force else None
        self.history[:] = result.messages
        self.previous_summary = result.summary
        self.opts.previous_summary = result.summary
        if self.store is not None and self.session_id is not None:
            self.store.append_compaction(self.session_id, result.summary, result.messages)
        if self.agent.hooks is not None:
            await self.agent.hooks.run(
                "PostCompact",
                {
                    "summary": result.summary,
                    "message_count": len(result.messages),
                    "read_files": result.read_files,
                    "modified_files": result.modified_files,
                },
                cwd=self.agent.ctx.cwd,
            )
        self.notify()
        return f"Compacted {before} messages into {len(result.messages)}."

    async def handle_slash(self, line: str) -> SlashOutcome:
        if not line.startswith("/"):
            return SlashOutcome(message=None)
        name, _, arg = line[1:].partition(" ")
        if name in ("exit", "quit"):
            return SlashOutcome(action="exit")
        if name == "help":
            return SlashOutcome(action="help")
        if name == "sessions":
            return SlashOutcome(action="sessions")
        if name == "theme":
            return SlashOutcome(action="theme", value=arg.strip())
        if self.state is None:
            self.state = SessionState()
        if name == "clear":
            self.history.clear()
            self.notify()
            return SlashOutcome(message="History cleared.")
        if name == "compact":
            message = (await self.run_compaction(force=True)) or "Nothing to compact."
            return SlashOutcome(message=message)
        result = handle_slash(line, self.state)
        if result is None:
            return SlashOutcome(message=f"Unknown command: {line}", error=True)
        self.notify()
        return SlashOutcome(message=result)

    async def resume_session(self, session_id: str) -> str:
        if self.store is None:
            return "Sessions are not enabled."
        try:
            loaded = self.store.load(session_id)
        except (OSError, ValueError) as e:
            return f"Could not load session {session_id}: {e}"
        self.history[:] = loaded.messages
        self.session_id = loaded.meta.id
        self.previous_summary = loaded.last_summary
        self.opts.session_id = loaded.meta.id
        self.opts.previous_summary = loaded.last_summary
        self.notify()
        return f"Resumed session {loaded.meta.id} ({len(loaded.messages)} messages)."

    async def _execute_agent_turn(self, message: Message | str) -> TurnResult:
        signal = asyncio.Event()
        self.current_signal = signal
        self.agent.signal = signal
        self.agent.ctx.signal = signal
        try:
            return await run_turn(self.history, message, self.agent)
        finally:
            self.current_signal = None
            self.agent.signal = None
            self.agent.ctx.signal = None

    async def execute_turn(self, line: str) -> TurnOutcome:
        line = line.strip()
        if not line:
            return TurnOutcome()
        self.last_prompt = line
        notices: list[str] = []
        auto = await self.run_compaction(force=False)
        if auto:
            notices.append(auto)
        if self.state is not None and self.state.checkpoints.git is not None:
            self.state.checkpoints.snapshot_all(f"before turn: {line[:60]}")
        if self.agent.hooks is not None:
            submitted = await self.agent.hooks.run(
                "UserPromptSubmit", {"prompt": line}, cwd=self.agent.ctx.cwd
            )
            if submitted.blocked:
                return TurnOutcome(error=f"prompt blocked by hook: {submitted.reason}")

        pending = list(self.state.pending_attachments) if self.state is not None else []
        if pending and self.state is not None:
            try:
                turn_input: Message | str = build_user_message(line, pending, self.agent.ctx.cwd)
            except AttachmentError as e:
                return TurnOutcome(error=f"attachment error: {e}")
            self.state.pending_attachments.clear()
        else:
            turn_input = line

        if self.state is not None and self.state.pending_skill:
            skill = self.state.skills.get(self.state.pending_skill)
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
            self.state.pending_skill = None

        if self.state is not None and self.state.workflow not in (None, "direct"):
            workflow_name = self.state.workflow
            try:
                wf_result = await run_workflow(
                    WorkflowChoice(workflow_name, "forced by /workflow"),
                    line,
                    WorkflowContext(
                        provider=self.agent.provider,
                        model=self.agent.model,
                        system=self.agent.system,
                        max_tokens=self.agent.max_tokens,
                    ),
                )
            except Exception as e:
                return TurnOutcome(error=f"error: {e}", notice="\n".join(notices) or None)
            self._record_usage(wf_result.usage)
            exceeded = self.budget.exceeded() if self.budget is not None else None
            return TurnOutcome(
                workflow_text=wf_result.text,
                workflow_steps=wf_result.steps_run,
                notice="\n".join(notices) or None,
                budget_exceeded=exceeded,
            )

        try:
            result = await self._execute_agent_turn(turn_input)
        except Exception as e:
            return TurnOutcome(error=f"error: {e}", notice="\n".join(notices) or None)
        if result.stop_reason == "error" and is_context_overflow_error(result.error):
            retry_input: Message | str = turn_input
            if self.history and self.history[-1]["role"] == "user":
                last_entry = self.history[-1]
                if not any(block["type"] == "tool_result" for block in last_entry["content"]):
                    retry_input = self.history.pop()
            notices.append("Context overflow — compacting and retrying…")
            await self.run_compaction(force=True)
            try:
                result = await self._execute_agent_turn(retry_input)
            except Exception as e:
                return TurnOutcome(error=f"error: {e}", notice="\n".join(notices))

        self._record_usage(result.usage)
        exceeded = self.budget.exceeded() if self.budget is not None else None
        return TurnOutcome(
            result=result,
            notice="\n".join(notices) or None,
            error=result.error,
            budget_exceeded=exceeded,
        )
