"""app.py: the Textual full-screen TUI for haaarrr."""

from __future__ import annotations

import asyncio
import inspect
from typing import Any

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Footer, Header

from haaarrr.agent.loop import LoopCallbacks
from haaarrr.permissions import PromptAnswer
from haaarrr.types import Message as ChatMessage
from haaarrr.types import ToolResultBlock, ToolUseBlock
from haaarrr.ui.repl import ReplOptions
from haaarrr.ui.tui.controller import TuiController, TurnOutcome
from haaarrr.ui.tui.modals import HelpModal, PermissionModal, SessionPickerModal
from haaarrr.ui.tui.panels import ActivityPanel, FilesPanel, UsagePanel
from haaarrr.ui.tui.widgets import (
    AssistantBlock,
    Composer,
    StatusBar,
    SystemBlock,
    ToolCard,
    Transcript,
    UserBlock,
)


class TurnStream(Message):
    def __init__(self, event: dict[str, Any]) -> None:
        self.event = event
        super().__init__()


class ToolStarted(Message):
    def __init__(self, call: ToolUseBlock) -> None:
        self.call = call
        super().__init__()


class ToolFinished(Message):
    def __init__(self, call: ToolUseBlock, result: ToolResultBlock) -> None:
        self.call = call
        self.result = result
        super().__init__()


class TurnFinished(Message):
    def __init__(self, outcome: TurnOutcome) -> None:
        self.outcome = outcome
        super().__init__()


class TuiApp(App[None]):
    TITLE = "haaarrr"
    SUB_TITLE = "coding agent"

    CSS = """
    Screen {
        layout: vertical;
    }
    #main-area {
        height: 1fr;
    }
    #chat-column {
        width: 1fr;
    }
    #sidebar {
        width: 38;
        border: round #444444;
        padding: 0 1;
    }
    .sidebar-panel {
        margin-bottom: 1;
    }
    #transcript {
        height: 1fr;
        border: round #444444;
        padding: 0 1;
    }
    .user-block {
        background: #1a2733;
        padding: 0 1;
        margin: 1 0 0 0;
    }
    .assistant-block {
        background: #101820;
        padding: 0 1;
        margin: 1 0 0 0;
    }
    .tool-card {
        background: #1c1c1c;
        padding: 0 1;
        margin: 0 0 0 2;
    }
    .system-block {
        color: #d6b656;
        margin: 1 0 0 0;
    }
    .error-block {
        color: #ff6b6b;
        margin: 1 0 0 0;
    }
    #composer {
        height: 5;
        border: round #5f87af;
    }
    #status-bar {
        height: 2;
        background: #1a1a1a;
        color: #aaaaaa;
        padding: 0 1;
    }
    PermissionModal {
        align: center middle;
    }
    #permission-dialog {
        width: 80;
        height: auto;
        max-height: 80%;
        background: #1a1a1a;
        border: thick yellow;
        padding: 1 2;
    }
    #permission-buttons {
        height: auto;
        margin-top: 1;
    }
    #help-dialog {
        width: 80;
        height: auto;
        background: #1a1a1a;
        border: thick cyan;
        padding: 1 2;
    }
    #session-dialog {
        width: 90;
        height: 70%;
        background: #1a1a1a;
        border: thick green;
        padding: 1 2;
    }
    #session-list {
        height: 1fr;
    }
    """

    BINDINGS = [
        Binding("ctrl+c", "abort", "Abort", priority=True),
        Binding("ctrl+d", "exit_app", "Quit", priority=True),
        Binding("ctrl+s", "sessions", "Sessions", priority=True),
    ]

    def __init__(self, opts: ReplOptions) -> None:
        super().__init__()
        self.opts = opts
        self.controller = TuiController(opts)
        self.permission_bridge = opts.permission_bridge
        if self.permission_bridge is not None:
            self.permission_bridge.handler = self.ask_permission
        self.current_assistant: AssistantBlock | None = None
        self.tool_cards: dict[str, ToolCard] = {}
        self.busy = False
        self.active_tools: dict[str, str] = {}
        self.tool_counts: dict[str, int] = {}
        self.skills_used: list[str] = []
        self._install_callbacks()

    def _install_callbacks(self) -> None:
        previous = self.opts.agent.callbacks

        def on_event(event: dict[str, Any]) -> None:
            if previous is not None and previous.on_event is not None:
                previous.on_event(event)
            self.post_message(TurnStream(event))

        def on_tool_start(call: ToolUseBlock) -> None:
            if previous is not None and previous.on_tool_start is not None:
                previous.on_tool_start(call)
            self.post_message(ToolStarted(call))

        def on_tool_end(call: ToolUseBlock, result: ToolResultBlock) -> None:
            if previous is not None and previous.on_tool_end is not None:
                previous.on_tool_end(call, result)
            self.post_message(ToolFinished(call, result))

        async def on_message(message: ChatMessage) -> None:
            if previous is not None and previous.on_message is not None:
                result = previous.on_message(message)
                if inspect.isawaitable(result):
                    await result

        self.opts.agent.callbacks = LoopCallbacks(
            on_event=on_event,
            on_tool_start=on_tool_start,
            on_tool_end=on_tool_end,
            on_message=on_message,
        )

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="main-area"):
            with Vertical(id="chat-column"):
                yield Transcript()
                yield Composer()
            with VerticalScroll(id="sidebar"):
                yield FilesPanel(self.opts.agent.ctx.cwd)
                yield UsagePanel()
                yield ActivityPanel()
        yield StatusBar()
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_status()
        self.refresh_side_panels()
        self.query_one(Composer).focus()

    @property
    def transcript(self) -> Transcript:
        return self.query_one(Transcript)

    @property
    def composer(self) -> Composer:
        return self.query_one(Composer)

    @property
    def status_bar(self) -> StatusBar:
        return self.query_one(StatusBar)

    @property
    def files_panel(self) -> FilesPanel:
        return self.query_one(FilesPanel)

    @property
    def usage_panel(self) -> UsagePanel:
        return self.query_one(UsagePanel)

    @property
    def activity_panel(self) -> ActivityPanel:
        return self.query_one(ActivityPanel)

    def refresh_status(self) -> None:
        self.controller.running = self.busy
        self.status_bar.refresh_status(self.controller)

    def refresh_side_panels(self) -> None:
        self.controller.running = self.busy
        self.usage_panel.refresh_usage(self.controller)
        self.activity_panel.refresh_activity(
            self.controller,
            active_tools=self.active_tools,
            tool_counts=self.tool_counts,
            skills_used=self.skills_used,
        )

    async def add_system(self, text: str, *, error: bool = False) -> None:
        await self.transcript.mount(SystemBlock(text, error=error))
        self.transcript.scroll_end(animate=False)

    async def ask_permission(self, call: ToolUseBlock) -> PromptAnswer:
        future: asyncio.Future[PromptAnswer] = asyncio.get_running_loop().create_future()

        def on_result(answer: PromptAnswer | None) -> None:
            if not future.done():
                future.set_result(answer or "deny")

        self.push_screen(PermissionModal(call), on_result)
        return await future

    @on(Composer.Submitted)
    async def handle_submit(self, event: Composer.Submitted) -> None:
        text = event.value.strip()
        if not text or self.busy:
            return
        if text in ("/exit", "/quit"):
            self.exit()
            return
        if text == "/help":
            self.push_screen(HelpModal())
            return
        if text == "/sessions":
            self.action_sessions()
            return
        if text.startswith("/"):
            result = await self.controller.handle_slash(text)
            if result is not None:
                await self.add_system(result)
                self.refresh_status()
                self.refresh_side_panels()
                return
            await self.add_system(f"Unknown command: {text}", error=True)
            return

        if self.opts.state is not None and self.opts.state.pending_skill:
            self.skills_used.append(self.opts.state.pending_skill)
        self.busy = True
        self.active_tools.clear()
        self.refresh_status()
        self.refresh_side_panels()
        self.tool_cards.clear()
        await self.transcript.mount(UserBlock(text))
        self.current_assistant = AssistantBlock()
        await self.transcript.mount(self.current_assistant)
        self.transcript.scroll_end(animate=False)
        self.run_worker(self._run_turn(text), group="turn", exclusive=True)

    async def _run_turn(self, text: str) -> None:
        outcome = await self.controller.execute_turn(text)
        self.post_message(TurnFinished(outcome))

    @on(TurnStream)
    def handle_stream(self, message: TurnStream) -> None:
        if self.current_assistant is None:
            return
        event = message.event
        event_type = event.get("type")
        if event_type == "text_delta":
            self.current_assistant.append_text(str(event.get("text") or ""))
        elif event_type == "thinking_delta":
            self.current_assistant.append_thinking(str(event.get("text") or ""))

    @on(ToolStarted)
    async def handle_tool_started(self, message: ToolStarted) -> None:
        call = message.call
        self.active_tools[call["id"]] = call["name"]
        self.tool_counts[call["name"]] = self.tool_counts.get(call["name"], 0) + 1
        if call["name"] == "use_skill":
            skill_name = call["input"].get("name")
            if isinstance(skill_name, str) and skill_name:
                self.skills_used.append(skill_name)
        self.files_panel.mark_call(call)
        self.refresh_side_panels()
        card = ToolCard(call)
        self.tool_cards[call["id"]] = card
        await self.transcript.mount(card)
        self.transcript.scroll_end(animate=False)

    @on(ToolFinished)
    async def handle_tool_finished(self, message: ToolFinished) -> None:
        self.active_tools.pop(message.call["id"], None)
        self.files_panel.refresh_tree()
        self.refresh_side_panels()
        card = self.tool_cards.get(message.call["id"])
        if card is not None:
            card.finish(message.call, message.result)
            self.transcript.scroll_end(animate=False)

    @on(TurnFinished)
    async def handle_turn_finished(self, message: TurnFinished) -> None:
        self.busy = False
        outcome = message.outcome
        if outcome.notice:
            await self.add_system(outcome.notice)
        if outcome.workflow_text is not None:
            if self.current_assistant is not None:
                self.current_assistant.set_text(outcome.workflow_text)
            if outcome.workflow_steps:
                await self.add_system("Workflow steps: " + ", ".join(outcome.workflow_steps))
        if outcome.error:
            await self.add_system(outcome.error, error=True)
        if outcome.budget_exceeded:
            await self.add_system(f"Budget stopped: {outcome.budget_exceeded}", error=True)
        if (
            self.current_assistant is not None
            and not self.current_assistant.reply_text
            and not self.current_assistant.thinking_text
            and outcome.workflow_text is None
        ):
            await self.current_assistant.remove()
        self.current_assistant = None
        self.active_tools.clear()
        self.refresh_status()
        self.refresh_side_panels()
        self.composer.focus()

    async def _resume_session(self, session_id: str) -> None:
        notice = await self.controller.resume_session(session_id)
        await self.add_system(notice)
        self.refresh_status()
        self.refresh_side_panels()

    def open_session_picker(self) -> None:
        if self.controller.store is None:
            self.run_worker(self.add_system("Sessions are not enabled.", error=True))
            return
        sessions = self.controller.store.list()

        def on_result(session_id: str | None) -> None:
            if session_id:
                self.run_worker(self._resume_session(session_id), group="session")

        self.push_screen(SessionPickerModal(sessions), on_result)

    def action_abort(self) -> None:
        if self.busy:
            self.controller.abort()
        elif self.composer.text:
            self.composer.clear()

    def action_exit_app(self) -> None:
        self.controller.abort()
        self.exit()

    def action_sessions(self) -> None:
        self.open_session_picker()
