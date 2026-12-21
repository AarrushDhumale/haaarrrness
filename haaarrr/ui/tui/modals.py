"""modals.py: permission, session picker, search, file viewer and help modals."""

from __future__ import annotations

import json

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from haaarrr.explain import describe_tool_call
from haaarrr.permissions import PromptAnswer
from haaarrr.session.store import SessionMeta
from haaarrr.skills import Skill
from haaarrr.types import ToolUseBlock
from haaarrr.ui.commands import command_help_text
from haaarrr.ui.tui.agents_view import AgentCard, AgentDiagram
from haaarrr.ui.tui.controller import TuiController
from haaarrr.ui.tui.file_viewer import FileViewerModal
from haaarrr.ui.tui.panels import ActivityPanel, UsagePanel
from haaarrr.ui.tui.theme import palette_for, widget_palette
from haaarrr.ui.tui.viewer import build_file_preview

__all__ = [
    "ActivityDetailModal",
    "FileViewerModal",
    "HelpModal",
    "PermissionModal",
    "SearchModal",
    "SessionPickerModal",
    "UsageDetailModal",
    "build_file_preview",
    "build_help_text",
]


class PermissionModal(ModalScreen[PromptAnswer]):
    BINDINGS = [
        Binding("y", "allow_once", "Allow once"),
        Binding("a", "allow_always", "Always allow"),
        Binding("n", "deny", "Deny"),
        Binding("escape", "deny", "Deny", show=False),
    ]

    def __init__(self, call: ToolUseBlock) -> None:
        super().__init__()
        self.call = call

    def compose(self) -> ComposeResult:
        palette = palette_for(self.app.theme)
        out = Text()
        out.append("Permission requested\n", style=f"bold {palette.warning}")
        out.append(describe_tool_call(self.call) + "\n", style=f"bold {palette.primary}")
        out.append(f"tool: {self.call['name']}\n", style=f"dim {palette.muted}")
        try:
            args = json.dumps(self.call["input"], indent=2, ensure_ascii=False)
        except Exception:
            args = str(self.call.get("input"))
        out.append(args[:4000], style=palette.text)
        with Vertical(id="permission-dialog"):
            yield Static(out, id="permission-text")
            with Horizontal(id="permission-buttons"):
                yield Button("Allow once (y)", id="allow-once", variant="success")
                yield Button("Always allow (a)", id="allow-always", variant="primary")
                yield Button("Deny (n)", id="deny", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "allow-once":
            self.dismiss("once")
        elif button_id == "allow-always":
            self.dismiss("always")
        else:
            self.dismiss("deny")

    def action_allow_once(self) -> None:
        self.dismiss("once")

    def action_allow_always(self) -> None:
        self.dismiss("always")

    def action_deny(self) -> None:
        self.dismiss("deny")


class SessionPickerModal(ModalScreen[str | None]):
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("up", "move(-1)", "Up", show=False, priority=True),
        Binding("down", "move(1)", "Down", show=False, priority=True),
        Binding("enter", "select", "Select", show=False, priority=True),
    ]

    def __init__(self, sessions: list[SessionMeta]) -> None:
        super().__init__()
        self.sessions = sessions
        self._by_id = {f"session-{index}": meta.id for index, meta in enumerate(sessions)}
        self._index = 0

    def compose(self) -> ComposeResult:
        with Vertical(id="session-dialog"):
            yield Static("Sessions (↑/↓ to move, Enter to select, Esc to cancel)", id="session-title")
            with VerticalScroll(id="session-list"):
                for index, meta in enumerate(self.sessions):
                    label = f"{meta.id}  ·  {meta.model}  ·  {meta.created_at}"
                    yield Button(label, id=f"session-{index}")
                if not self.sessions:
                    yield Static("No saved sessions yet.")
                yield Button("Cancel", id="session-cancel")
            yield Static(id="session-hint")

    def on_mount(self) -> None:
        buttons = self._buttons()
        if buttons:
            buttons[0].add_class("selected")
            buttons[0].focus()

    def _buttons(self) -> list[Button]:
        return list(self.query(Button))

    def action_move(self, delta: int) -> None:
        buttons = self._buttons()
        if not buttons:
            return
        self._index = max(0, min(len(buttons) - 1, self._index + delta))
        for index, button in enumerate(buttons):
            button.set_class(index == self._index, "selected")
        buttons[self._index].focus()

    def action_select(self) -> None:
        buttons = self._buttons()
        if not buttons:
            self.dismiss(None)
            return
        button_id = buttons[min(self._index, len(buttons) - 1)].id or ""
        if button_id == "session-cancel":
            self.dismiss(None)
            return
        self.dismiss(self._by_id.get(button_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "session-cancel":
            self.dismiss(None)
            return
        self.dismiss(self._by_id.get(button_id))

    def action_cancel(self) -> None:
        self.dismiss(None)


class SearchModal(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def compose(self) -> ComposeResult:
        with Vertical(id="search-dialog"):
            yield Static("Search transcript", id="search-title")
            yield Input(placeholder="text to find…", id="search-input")

    def on_mount(self) -> None:
        self.call_after_refresh(self._focus_search)

    def _focus_search(self) -> None:
        self.query_one("#search-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.dismiss(event.value.strip() or None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class UsageDetailModal(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close", "Close", show=False),
        Binding("q", "close", "Close", show=False),
    ]

    def __init__(self, controller: TuiController) -> None:
        super().__init__()
        self.controller = controller

    def compose(self) -> ComposeResult:
        palette = palette_for(self.app.theme)
        with Vertical(id="usage-detail-dialog"):
            yield Static(
                Text("Usage", style=f"bold {palette.title_color}"),
                id="usage-detail-title",
            )
            yield UsagePanel(id="usage-detail-panel", classes="detail-panel")
            yield Static(
                Text("Esc / q to close", style=f"dim {palette.muted}"),
                id="detail-hint",
            )

    def on_mount(self) -> None:
        self._refresh()
        self.set_interval(0.4, self._refresh)

    def _refresh(self) -> None:
        try:
            panel = self.query_one("#usage-detail-panel", UsagePanel)
        except Exception:
            return
        panel.refresh_usage(self.controller)

    def action_close(self) -> None:
        self.dismiss(None)


class ActivityDetailModal(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close", "Close", show=False),
        Binding("q", "close", "Close", show=False),
    ]

    def __init__(self, controller: TuiController) -> None:
        super().__init__()
        self.controller = controller
        self._hovered_card_id: int | None = None
        self._refreshing = False

    def compose(self) -> ComposeResult:
        palette = palette_for(self.app.theme)
        with Vertical(id="activity-detail-dialog"):
            yield Static(
                Text("Activity", style=f"bold {palette.title_color}"),
                id="activity-detail-title",
            )
            yield AgentDiagram(self.controller, id="agent-diagram")
            yield Static("", id="agent-task-pane")
            with VerticalScroll(id="activity-details-scroll"):
                yield ActivityPanel(
                    id="activity-detail-panel",
                    classes="detail-panel",
                )
            yield Static(
                Text("Esc / q to close  ·  hover or click an agent to view its task",
                     style=f"dim {palette.muted}"),
                id="detail-hint",
            )

    async def on_mount(self) -> None:
        await self._refresh()
        self.set_interval(0.35, self._schedule_refresh)

    def _schedule_refresh(self) -> None:
        if not self._refreshing:
            self.run_worker(self._refresh(), group="activity-detail-refresh")

    async def _refresh(self) -> None:
        self._refreshing = True
        try:
            try:
                diagram = self.query_one(AgentDiagram)
                panel = self.query_one("#activity-detail-panel", ActivityPanel)
            except Exception:
                return
            await diagram.rebuild()
            panel.refresh_activity(self.controller)
            active_id = (
                self._hovered_card_id
                if self._hovered_card_id is not None
                else diagram.selected_id
            )
            self._show_task(active_id)
        finally:
            self._refreshing = False

    def _show_task(self, node_id: int | None) -> None:
        try:
            pane = self.query_one("#agent-task-pane", Static)
            diagram = self.query_one(AgentDiagram)
        except Exception:
            return
        node = diagram.node(node_id)
        palette = widget_palette(self)
        if node is None:
            pane.update(
                Text("Select or hover an agent to view its task.", style=f"dim {palette.muted}")
            )
            return
        status_color = {
            "running": palette.warning,
            "busy": palette.warning,
            "done": palette.success,
            "idle": palette.muted,
            "failed": palette.error,
        }.get(node.status, palette.text)
        out = Text()
        out.append(node.name, style=f"bold {palette.primary}")
        meta = f"[{node.role}]" if not node.tier else f"[{node.role} · {node.tier}]"
        out.append(f"  {meta}  ", style=f"dim {palette.muted}")
        out.append(f"{node.status}", style=f"bold {status_color}")
        out.append(f"  ${node.cost_usd:.4f}\n", style=f"dim {palette.muted}")
        out.append("Task: ", style=f"bold {palette.accent}")
        task = node.task or "(no task description)"
        out.append(task[:900] + ("…" if len(task) > 900 else ""), style=palette.text)
        pane.update(out)

    @on(AgentCard.Selected)
    def handle_card_selected(self, event: AgentCard.Selected) -> None:
        self._hovered_card_id = None
        try:
            diagram = self.query_one(AgentDiagram)
        except Exception:
            return
        diagram.select(event.node_id)
        self._show_task(event.node_id)

    @on(AgentCard.Hovered)
    def handle_card_hovered(self, event: AgentCard.Hovered) -> None:
        if event.entered:
            self._hovered_card_id = event.node_id
            self._show_task(event.node_id)
            return
        if self._hovered_card_id == event.node_id:
            self._hovered_card_id = None
            try:
                diagram = self.query_one(AgentDiagram)
            except Exception:
                return
            self._show_task(diagram.selected_id)

    def action_close(self) -> None:
        self.dismiss(None)


def build_help_text(skills: dict[str, Skill] | None = None) -> str:
    lines = ["Commands", command_help_text()]
    if skills:
        lines.extend(
            [
                "",
                "Skills  (use /skill <name> to load one for your next message)",
            ]
        )
        width = max(len(name) for name in skills)
        for name in sorted(skills):
            skill = skills[name]
            lines.append(f"  {name:<{width}}  {skill.description}  [{skill.mode}]")
    lines.extend(
        [
            "",
            "Keys",
            "  Enter                     send message",
            "  Shift+Enter               newline",
            "  Up / Down                 input history at first/last line",
            "  Tab                       complete slash command / skill",
            "  Esc                       close modal",
            "  PageUp / PageDown         scroll transcript",
            "  Ctrl+F                    search transcript",
            "  F2                        toggle sidebar",
            "  F4                        cycle theme (dark/light)",
            "  Ctrl+C                    abort running turn / clear input",
            "  Ctrl+D                    quit",
            "  Ctrl+S                    open session picker",
            "",
            "Bottom bar / activity",
            "  Click Usage               open detailed usage modal",
            "  Click Activity            open detailed activity modal",
            "  Hover/click agent card    view an agent's current task in the diagram",
            "",
            "Files / viewer",
            "  Click a directory         collapse / expand it",
            "  Click a file              open it in a viewer tab",
            "  Viewer tabs               click / [ ] switch, × or Ctrl+W close",
            "  Ctrl+P                    quick-open another file in a tab",
            "  Click ▾ / ▸ in gutter     fold or expand function / loop blocks",
            "  Outline dropdown          jump to a function, class or loop",
            "  Ctrl+F / Ctrl+G           find in file / go to line",
            "  w / l / + / -             wrap / line numbers / spacing zoom",
            "  o / r                     open in external editor / reload",
            "  Esc / q                   close viewer (tabs are kept)",
        ]
    )
    return "\n".join(lines)


HELP_TEXT = build_help_text()


class HelpModal(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("enter", "close", "Close", show=False),
    ]

    def __init__(self, skills: dict[str, Skill] | None = None) -> None:
        super().__init__()
        self.skills = skills or {}

    def compose(self) -> ComposeResult:
        palette = palette_for(self.app.theme)
        body = Text(build_help_text(self.skills), style=palette.text)
        with Vertical(id="help-dialog"):
            with VerticalScroll(id="help-scroll"):
                yield Static(body, id="help-text")
            yield Button("Close", id="help-close", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
