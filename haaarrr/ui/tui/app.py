"""app.py: the Textual full-screen TUI for haaarrr."""

from __future__ import annotations

import asyncio
import inspect
import os
from pathlib import Path
from typing import Any

from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Footer, Header

from haaarrr.agent.loop import LoopCallbacks
from haaarrr.permissions import PromptAnswer
from haaarrr.types import Message as ChatMessage
from haaarrr.types import ToolResultBlock, ToolUseBlock
from haaarrr.ui.commands import SLASH_COMMANDS
from haaarrr.ui.repl import ReplOptions
from haaarrr.ui.tui.banner import BrandMark
from haaarrr.ui.tui.controller import TuiController, TurnOutcome
from haaarrr.ui.tui.modals import (
    ActivityDetailModal,
    FileViewerModal,
    HelpModal,
    PermissionModal,
    SearchModal,
    SessionPickerModal,
    UsageDetailModal,
)
from haaarrr.ui.tui.panels import ActivityChip, FilesPanel, UsageChip, WorkflowLog
from haaarrr.ui.tui.theme import (
    THEME_ALIASES,
    palette_for,
    register_textual_themes,
    resolve_theme_name,
)
from haaarrr.ui.tui.viewer import ViewerWorkspace
from haaarrr.ui.tui.widgets import (
    AssistantBlock,
    Composer,
    SlashHints,
    StatusBar,
    SystemBlock,
    ThinkingBlock,
    ToolCard,
    Transcript,
    UserBlock,
    WorkflowPrompt,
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


class StateChanged(Message):
    """Posted when controller state/activity changes so the chrome refreshes once."""


class TuiApp(App[None]):
    TITLE = "haaarrr"
    SUB_TITLE = "coding agent"
    COMMAND_PALETTE_BINDING = "f1"

    busy: reactive[bool] = reactive(False)

    CSS = """
    Screen {
        layout: vertical;
        background: $hr-background;
        color: $foreground;
    }
    #main-area {
        height: 1fr;
    }
    #chat-column {
        width: 1fr;
    }
    #sidebar {
        width: 42;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-surface;
    }
    #files-scroll {
        height: 1fr;
        width: 1fr;
    }
    .sidebar-panel {
        margin-bottom: 0;
        height: auto;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-panel;
        text-wrap: nowrap;
    }
    #files-panel {
        border: round $primary;
    }
    #workflow-panel {
        height: 1fr;
        width: 1fr;
        border: round $accent;
        padding: 0 1;
        background: $hr-panel;
    }
    .workflow-title {
        height: 1;
    }
    .workflow-prompt {
        margin: 1 0 0 0;
        padding: 0;
    }
    .workflow-thinking {
        margin: 0 0 1 0;
        padding: 0;
    }
    #workflow-panel .tool-card {
        margin: 0 0 1 0;
        padding: 0 1;
    }
    #workflow-panel .system-block, #workflow-panel .error-block {
        margin: 0 0 1 0;
    }
    #bottom-bar {
        height: 1;
        width: 100%;
    }
    .usage-chip, .activity-chip {
        height: 1;
        width: 1fr;
        padding: 0 1;
        background: $hr-panel;
        color: $foreground-muted;
    }
    .usage-chip:hover, .activity-chip:hover {
        background: $hr-selected-bg;
        color: $foreground;
    }
    #transcript {
        height: 1fr;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-background;
    }
    #brand-mark {
        height: auto;
        width: 100%;
        padding: 1 0 0 0;
        content-align: center top;
        text-wrap: nowrap;
    }
    #welcome-panel {
        height: auto;
        width: 100%;
        margin: 1 0 0 0;
        content-align: center top;
        text-wrap: nowrap;
    }
    .user-block {
        background: $hr-user-bg;
        padding: 0 1;
        margin: 1 0 0 0;
    }
    .assistant-block {
        background: $hr-assistant-bg;
        padding: 0 1;
        margin: 1 0 0 0;
    }
    .tool-card {
        background: $hr-tool-bg;
        padding: 0 1;
        margin: 0 0 0 2;
    }
    .system-block {
        color: $hr-system;
        margin: 1 0 0 0;
    }
    .error-block {
        color: $error;
        margin: 1 0 0 0;
    }
    #slash-hints {
        height: auto;
        max-height: 13;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-surface;
    }
    #composer {
        height: 5;
        border: round $hr-border-focus;
        background: $hr-surface;
    }
    #status-bar {
        height: 2;
        background: $hr-panel;
        color: $foreground-muted;
        padding: 0 1;
    }
    PermissionModal, SearchModal, FileViewerModal, QuickOpenModal {
        align: center middle;
    }
    #permission-dialog {
        width: 90%;
        max-width: 80;
        height: auto;
        max-height: 80%;
        background: $hr-panel;
        border: thick $warning;
        padding: 1 2;
    }
    #permission-buttons {
        height: auto;
        margin-top: 1;
    }
    #help-dialog {
        width: 92%;
        max-width: 92;
        height: 85%;
        background: $hr-panel;
        border: thick $primary;
        padding: 1 2;
    }
    #help-scroll {
        height: 1fr;
    }
    #session-dialog {
        width: 92%;
        max-width: 90;
        height: 70%;
        background: $hr-panel;
        border: thick $success;
        padding: 1 2;
    }
    #session-list {
        height: 1fr;
    }
    #session-list Button.selected {
        border: heavy $primary;
        background: $hr-selected-bg;
    }
    #search-dialog {
        width: 80%;
        max-width: 70;
        height: auto;
        background: $hr-panel;
        border: thick $primary;
        padding: 1 2;
    }
    #search-input {
        margin-top: 1;
    }
    #file-dialog {
        width: 94%;
        max-width: 130;
        height: 90%;
        background: $hr-panel;
        border: thick $primary;
        padding: 0 1;
    }
    #viewer-tabs {
        height: 1;
        width: 1fr;
        padding: 0;
    }
    .viewer-tab {
        height: 1;
        width: auto;
        padding: 0 1;
        background: $hr-panel;
        color: $foreground-muted;
    }
    .viewer-tab.active {
        background: $hr-selected-bg;
        color: $foreground;
        text-style: bold;
    }
    .viewer-tab:hover {
        background: $hr-surface;
        color: $foreground;
    }
    .viewer-tab-close {
        height: 1;
        width: 2;
        padding: 0;
        color: $foreground-muted;
    }
    .viewer-tab-close:hover {
        color: $error;
        background: $hr-selected-bg;
    }
    .viewer-tab-empty {
        height: 1;
        padding: 0 1;
    }
    #viewer-toolbar {
        height: 1;
        width: 1fr;
    }
    #viewer-outline {
        width: 48;
        height: 1;
        min-height: 1;
        border: none;
        padding: 0;
        background: $hr-surface;
        margin: 0 0 0 1;
    }
    #viewer-meta {
        width: 1fr;
        height: 1;
        color: $foreground-muted;
        text-align: right;
        padding: 0 1;
    }
    #viewer-status {
        height: 1;
        width: 1fr;
        color: $foreground-muted;
        padding: 0 1;
        text-wrap: nowrap;
    }
    #viewer-input-row {
        height: 1;
        display: none;
        padding: 0 1;
        background: $hr-surface;
    }
    #viewer-input-label {
        width: 11;
        height: 1;
        color: $primary;
    }
    #viewer-input {
        width: 1fr;
        height: 1;
        min-height: 1;
        border: none;
        padding: 0;
        background: $hr-surface;
    }
    #viewer-body {
        height: 1fr;
        width: 1fr;
        border: round $hr-border;
        padding: 0;
        background: $hr-code-bg;
    }
    .code-view {
        height: 1fr;
        width: 1fr;
        overflow-x: auto;
        overflow-y: auto;
        padding: 0 1;
        background: $hr-code-bg;
    }
    .code-row {
        height: auto;
        width: auto;
        margin: 0;
        padding: 0;
        text-wrap: nowrap;
    }
    .code-view.wrap-on .code-row {
        text-wrap: wrap;
    }
    .code-view.density-comfortable .code-row {
        margin-bottom: 1;
    }
    #viewer-markdown {
        height: 1fr;
        width: 1fr;
        padding: 0 1;
        background: $hr-code-bg;
    }
    #viewer-markdown-body {
        height: auto;
    }
    #viewer-message {
        height: auto;
        padding: 1 1;
    }
    #file-hint {
        height: 1;
        margin-top: 0;
        color: $foreground-muted;
        padding: 0 1;
    }
    #quick-open-dialog {
        width: 85%;
        max-width: 90;
        height: 70%;
        background: $hr-panel;
        border: thick $primary;
        padding: 1 2;
    }
    #quick-open-title {
        height: 1;
        text-style: bold;
        color: $primary;
    }
    #quick-open-input {
        height: 3;
        margin: 1 0;
    }
    #quick-open-list {
        height: 1fr;
        border: round $hr-border;
        background: $hr-surface;
    }
    UsageDetailModal, ActivityDetailModal {
        align: center middle;
    }
    #usage-detail-dialog {
        width: 92%;
        max-width: 80;
        height: auto;
        background: $hr-panel;
        border: thick $success;
        padding: 1 2;
    }
    #usage-detail-title, #activity-detail-title {
        height: 1;
        text-style: bold;
    }
    .detail-panel {
        height: auto;
        border: none;
        padding: 0;
        background: $hr-panel;
    }
    #detail-hint {
        height: 1;
        margin-top: 1;
    }
    #activity-detail-dialog {
        width: 94%;
        max-width: 120;
        height: 90%;
        background: $hr-panel;
        border: thick $accent;
        padding: 1 2;
    }
    #agent-diagram {
        height: 1fr;
        width: 1fr;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-code-bg;
    }
    .agent-row {
        height: auto;
        width: 1fr;
    }
    .agent-connector {
        height: auto;
        width: auto;
        padding: 0;
    }
    .agent-card {
        height: auto;
        width: auto;
        padding: 0 1;
        border: round $hr-border;
        background: $hr-surface;
    }
    .agent-card.status-running, .agent-card.status-busy {
        border: round $warning;
    }
    .agent-card.status-done {
        border: round $success;
    }
    .agent-card.status-failed {
        border: round $error;
    }
    .agent-card.status-idle {
        border: round $hr-border;
    }
    .agent-card.selected, .agent-card:hover {
        border: heavy $primary;
        background: $hr-selected-bg;
    }
    .agent-empty {
        height: auto;
        padding: 0 1;
    }
    #agent-task-pane {
        height: 5;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-surface;
        text-wrap: wrap;
    }
    #activity-details-scroll {
        height: 6;
        border: round $hr-border;
        padding: 0 1;
        background: $hr-panel;
    }
    #activity-detail-panel {
        height: auto;
        border: none;
        padding: 0;
        background: $hr-panel;
    }
    """

    BINDINGS = [
        Binding("ctrl+c", "abort", "Abort", priority=True),
        Binding("ctrl+d", "exit_app", "Quit", priority=True),
        Binding("ctrl+s", "sessions", "Sessions", priority=True),
        Binding("ctrl+f", "search_transcript", "Search", priority=True),
        Binding("pageup", "transcript_page_up", "PgUp", show=False, priority=True),
        Binding("pagedown", "transcript_page_down", "PgDn", show=False, priority=True),
        Binding("f2", "toggle_sidebar", "Sidebar"),
        Binding("f4", "cycle_theme", "Theme"),
    ]

    def __init__(self, opts: ReplOptions) -> None:
        super().__init__()
        register_textual_themes(self)
        self.theme = resolve_theme_name(os.environ.get("HAAARRR_THEME"))
        self.opts = opts
        self.controller = TuiController(opts)
        self.controller.subscribe(self._notify_state_changed)
        self.permission_bridge = opts.permission_bridge
        if self.permission_bridge is not None:
            self.permission_bridge.handler = self.ask_permission
        self.current_assistant: AssistantBlock | None = None
        self.current_thinking: ThinkingBlock | None = None
        self.tool_cards: dict[str, ToolCard] = {}
        self.viewer_workspace = ViewerWorkspace(Path(opts.agent.ctx.cwd))
        self._sidebar_visible: bool | None = None
        self._last_search: str | None = None
        self._search_index = 0
        self._install_callbacks()

    def _notify_state_changed(self) -> None:
        self.post_message(StateChanged())

    def watch_busy(self, busy: bool) -> None:
        self.controller.running = busy
        if self.is_running:
            self._refresh_chrome()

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
                yield SlashHints()
                yield Composer()
            with Vertical(id="sidebar"):
                yield BrandMark()
                with VerticalScroll(id="files-scroll"):
                    yield FilesPanel(self.opts.agent.ctx.cwd)
                yield WorkflowLog()
        yield StatusBar()
        with Horizontal(id="bottom-bar"):
            yield UsageChip()
            yield ActivityChip()
        yield Footer()

    def on_mount(self) -> None:
        self.composer.tab_completer = self._complete_slash
        self.apply_responsive_layout(self.size.width)
        self.refresh_status()
        self.refresh_side_panels()
        self.update_slash_hints()
        self.set_interval(0.4, self._refresh_live_chips)
        for notice in self.controller.opts.notices:
            self.call_after_refresh(self.add_system, notice, error=True)
        self.composer.focus()

    def on_resize(self, event: events.Resize) -> None:
        self.apply_responsive_layout(event.size.width)

    def apply_responsive_layout(self, width: int | None = None) -> None:
        if not self.is_running:
            return
        if width is None:
            width = self.size.width
        sidebar = self.query_one("#sidebar", Vertical)
        narrow = width < 95
        if self._sidebar_visible is None:
            sidebar.display = not narrow
        else:
            sidebar.display = self._sidebar_visible
        if sidebar.display:
            if width >= 110:
                sidebar.styles.width = 38
            else:
                sidebar.styles.width = max(24, min(32, width // 3))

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
    def workflow_log(self) -> WorkflowLog:
        return self.query_one(WorkflowLog)

    @property
    def usage_chip(self) -> UsageChip:
        return self.query_one(UsageChip)

    @property
    def activity_chip(self) -> ActivityChip:
        return self.query_one(ActivityChip)

    @property
    def suggestions(self) -> SlashHints:
        return self.query_one(SlashHints)

    def refresh_status(self) -> None:
        self.status_bar.refresh_status(self.controller)

    def refresh_side_panels(self) -> None:
        self.files_panel.refresh_tree()
        self.usage_chip.refresh_usage(self.controller)
        self.activity_chip.refresh_activity(self.controller)

    def _refresh_live_chips(self) -> None:
        if not self.is_running:
            return
        try:
            self.usage_chip.refresh_usage(self.controller)
            self.activity_chip.refresh_activity(self.controller)
        except Exception:
            return

    def _refresh_chrome(self) -> None:
        self.refresh_status()
        self.refresh_side_panels()

    @on(StateChanged)
    def handle_state_changed(self) -> None:
        self._refresh_chrome()

    def _refresh_theme_widgets(self) -> None:
        for block in self.transcript.children:
            refresh = getattr(block, "refresh_theme", None)
            if callable(refresh):
                refresh()
        self.refresh_status()
        self.refresh_side_panels()
        self.query_one(BrandMark).refresh_theme()
        self.workflow_log.refresh_theme()
        self.update_slash_hints()

    def apply_theme(self, value: str) -> str:
        choice = value.strip().lower()
        if not choice:
            return f"Theme: {self.theme} (available: dark, light)"
        if choice not in THEME_ALIASES:
            return f"Unknown theme '{value}'. Choose: dark, light"
        resolved = resolve_theme_name(choice)
        self.theme = resolved
        self._refresh_theme_widgets()
        label = "light" if not palette_for(resolved).dark else "dark"
        return f"Theme set to {label}"

    async def add_system(self, text: str, *, error: bool = False) -> None:
        await self.transcript.add_block(SystemBlock(text, error=error))
        self.transcript.scroll_end(animate=False)

    async def add_workflow_system(self, text: str, *, error: bool = False) -> None:
        await self.workflow_log.add_block(SystemBlock(text, error=error))

    def update_slash_hints(self) -> None:
        if not self.is_running:
            return
        text = self.composer.text
        hints: list[tuple[str, str]] = []
        if "\n" not in text and text.startswith("/"):
            body = text[1:]
            state = self.controller.state or self.opts.state
            if " " in body:
                command, arg = body.split(" ", 1)
                if command in ("skill", "skills") and state is not None:
                    prefix = arg.strip().lower()
                    for name in sorted(state.skills):
                        if name.lower().startswith(prefix):
                            hints.append(
                                (f"/{command} {name}", state.skills[name].description)
                            )
            else:
                prefix = body.lower()
                for info in SLASH_COMMANDS:
                    name = info.usage[1:].split()[0]
                    if name.startswith(prefix):
                        hints.append((info.usage, info.description))
        self.suggestions.set_hints(hints)

    @on(Composer.Changed)
    def handle_composer_changed(self) -> None:
        self.update_slash_hints()

    def _complete_slash(self, text: str) -> str | None:
        if "\n" in text or not text.startswith("/"):
            return None
        body = text[1:]
        state = self.controller.state or self.opts.state
        if " " in body:
            command, arg = body.split(" ", 1)
            if command in ("skill", "skills") and state is not None:
                prefix = arg.strip().lower()
                matches = [
                    name for name in sorted(state.skills) if name.lower().startswith(prefix)
                ]
                if matches:
                    return f"/{command} {matches[0]}"
            return None
        if not body:
            return None
        prefix = body.lower()
        for info in SLASH_COMMANDS:
            name = info.usage[1:].split()[0]
            if name.startswith(prefix):
                suffix = " " if " " in info.usage else ""
                return f"/{name}{suffix}"
        return None

    async def ask_permission(self, call: ToolUseBlock) -> PromptAnswer:
        future: asyncio.Future[PromptAnswer] = asyncio.get_running_loop().create_future()

        def on_result(answer: PromptAnswer | None) -> None:
            if not future.done():
                future.set_result(answer or "deny")

        self.push_screen(PermissionModal(call), on_result)
        return await future

    def _restore_composer(self, result: None) -> None:
        self.composer.focus()

    def open_help(self) -> None:
        state = self.controller.state or self.opts.state
        skills = state.skills if state is not None else {}
        self.push_screen(HelpModal(skills), self._restore_composer)

    def open_file(self, path: str) -> None:
        self.viewer_workspace.open(path, dark=palette_for(self.theme).dark)
        self.push_screen(
            FileViewerModal(self.viewer_workspace),
            self._restore_composer,
        )

    @on(FilesPanel.FileOpenRequested)
    def handle_file_open(self, message: FilesPanel.FileOpenRequested) -> None:
        self.open_file(message.path)

    def open_usage_details(self) -> None:
        self.push_screen(UsageDetailModal(self.controller), self._restore_composer)

    def open_activity_details(self) -> None:
        self.push_screen(ActivityDetailModal(self.controller), self._restore_composer)

    @on(UsageChip.Clicked)
    def handle_usage_clicked(self) -> None:
        self.open_usage_details()

    @on(ActivityChip.Clicked)
    def handle_activity_clicked(self) -> None:
        self.open_activity_details()

    @on(Composer.Submitted)
    async def handle_submit(self, event: Composer.Submitted) -> None:
        text = event.value.strip()
        if not text or self.busy:
            return
        if text.startswith("/"):
            outcome = await self.controller.handle_slash(text)
            if outcome.action == "exit":
                self.exit()
                return
            if outcome.action == "help":
                self.open_help()
                return
            if outcome.action == "sessions":
                self.action_sessions()
                return
            if outcome.action == "theme":
                message = self.apply_theme(outcome.value or "")
                await self.add_system(message)
                return
            if outcome.message is not None:
                await self.add_system(outcome.message, error=outcome.error)
            self.update_slash_hints()
            return

        state = self.controller.state or self.opts.state
        if state is not None and state.pending_skill:
            self.controller.record_skill(state.pending_skill)
        self.busy = True
        self.controller.clear_active_tools()
        self.tool_cards.clear()
        await self.workflow_log.add_block(WorkflowPrompt(text))
        await self.transcript.add_block(UserBlock(text))
        self.current_thinking = None
        self.current_assistant = AssistantBlock()
        await self.transcript.add_block(self.current_assistant)
        self.transcript.scroll_end(animate=False)
        self.update_slash_hints()
        self.run_worker(self._run_turn(text), group="turn", exclusive=True)

    async def _run_turn(self, text: str) -> None:
        outcome = await self.controller.execute_turn(text)
        self.post_message(TurnFinished(outcome))

    @on(TurnStream)
    async def handle_stream(self, message: TurnStream) -> None:
        if self.current_assistant is None:
            return
        event = message.event
        event_type = event.get("type")
        if event_type == "text_delta":
            self.current_assistant.append_text(str(event.get("text") or ""))
        elif event_type == "thinking_delta":
            chunk = str(event.get("text") or "")
            if not chunk:
                return
            if self.current_thinking is None:
                self.current_thinking = ThinkingBlock()
                await self.workflow_log.add_block(self.current_thinking)
            self.current_thinking.append_thinking(chunk)

    @on(ToolStarted)
    async def handle_tool_started(self, message: ToolStarted) -> None:
        call = message.call
        if self.current_assistant is not None:
            self.current_assistant.break_paragraph()
        if self.current_thinking is not None:
            # Later reasoning gets its own block, below this tool call.
            self.current_thinking.flush_render()
            self.current_thinking = None
        self.files_panel.mark_call(call)
        self.controller.tool_started(call)
        card = ToolCard(call)
        self.tool_cards[call["id"]] = card
        await self.workflow_log.add_block(card)

    @on(ToolFinished)
    async def handle_tool_finished(self, message: ToolFinished) -> None:
        self.controller.tool_finished(message.call)
        card = self.tool_cards.get(message.call["id"])
        if card is not None:
            card.finish(message.call, message.result)

    @on(TurnFinished)
    async def handle_turn_finished(self, message: TurnFinished) -> None:
        outcome = message.outcome
        if outcome.notice:
            await self.add_workflow_system(outcome.notice)
        if outcome.workflow_text is not None:
            if self.current_assistant is not None:
                self.current_assistant.set_text(outcome.workflow_text)
            if outcome.workflow_steps:
                await self.add_workflow_system(
                    "Workflow steps: " + ", ".join(outcome.workflow_steps)
                )
        if outcome.error:
            await self.add_workflow_system(outcome.error, error=True)
        if outcome.budget_exceeded:
            await self.add_workflow_system(
                f"Budget stopped: {outcome.budget_exceeded}", error=True
            )
        if self.current_assistant is not None:
            self.current_assistant.flush_render()
        if self.current_thinking is not None:
            self.current_thinking.flush_render()
        self.current_thinking = None
        if (
            self.current_assistant is not None
            and not self.current_assistant.reply_text
            and not self.current_assistant.thinking_text
            and outcome.workflow_text is None
        ):
            await self.current_assistant.remove()
        self.current_assistant = None
        self.controller.clear_active_tools()
        self.busy = False
        self.composer.focus()

    async def _resume_session(self, session_id: str) -> None:
        notice = await self.controller.resume_session(session_id)
        await self.add_system(notice)

    def open_session_picker(self) -> None:
        if self.controller.store is None:
            self.run_worker(self.add_system("Sessions are not enabled.", error=True))
            return
        sessions = self.controller.store.list()

        def on_result(session_id: str | None) -> None:
            if session_id:
                self.run_worker(self._resume_session(session_id), group="session")

        self.push_screen(SessionPickerModal(sessions), on_result)

    async def _run_search(self, query: str) -> None:
        matches = self.transcript.find_matches(query)
        if not matches:
            await self.add_system(f"No matches for '{query}'.", error=True)
            return
        if self._last_search != query:
            self._last_search = query
            self._search_index = 0
        else:
            self._search_index = (self._search_index + 1) % len(matches)
        match = matches[self._search_index]
        match.scroll_visible(animate=False)
        await self.add_system(
            f"Match {self._search_index + 1}/{len(matches)} for '{query}'."
        )

    def action_search_transcript(self) -> None:
        screen = self.screen
        if isinstance(screen, FileViewerModal):
            screen.run_worker(screen.action_find())
            return
        if len(self.screen_stack) > 1:
            return

        def on_result(query: str | None) -> None:
            if query:
                self.run_worker(self._run_search(query), group="search")
            else:
                self.composer.focus()

        self.push_screen(SearchModal(), on_result)

    def action_transcript_page_up(self) -> None:
        screen = self.screen
        if isinstance(screen, FileViewerModal):
            screen.action_viewer_page_up()
            return
        if len(self.screen_stack) > 1:
            return
        self.transcript.scroll_page(-1)

    def action_transcript_page_down(self) -> None:
        screen = self.screen
        if isinstance(screen, FileViewerModal):
            screen.action_viewer_page_down()
            return
        if len(self.screen_stack) > 1:
            return
        self.transcript.scroll_page(1)

    def action_toggle_sidebar(self) -> None:
        sidebar = self.query_one("#sidebar", Vertical)
        self._sidebar_visible = not sidebar.display
        self.apply_responsive_layout(self.size.width)

    def action_cycle_theme(self) -> None:
        current = palette_for(self.theme)
        message = self.apply_theme("light" if current.dark else "dark")
        self.run_worker(self.add_system(message))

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
