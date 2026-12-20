"""modals.py: permission, session picker and help modals for the TUI."""

from __future__ import annotations

import json

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from haaarrr.explain import describe_tool_call
from haaarrr.permissions import PromptAnswer
from haaarrr.session.store import SessionMeta
from haaarrr.types import ToolUseBlock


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
        out = Text()
        out.append("Permission requested\n", style="bold yellow")
        out.append(describe_tool_call(self.call) + "\n", style="bold cyan")
        out.append(f"tool: {self.call['name']}\n", style="dim")
        try:
            args = json.dumps(self.call["input"], indent=2, ensure_ascii=False)
        except Exception:
            args = str(self.call.get("input"))
        out.append(args[:4000])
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
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, sessions: list[SessionMeta]) -> None:
        super().__init__()
        self.sessions = sessions
        self._by_id = {f"session-{index}": meta.id for index, meta in enumerate(sessions)}

    def compose(self) -> ComposeResult:
        with Vertical(id="session-dialog"):
            yield Static("Sessions (Esc to cancel)", id="session-title")
            with VerticalScroll(id="session-list"):
                for index, meta in enumerate(self.sessions):
                    label = f"{meta.id}  ·  {meta.model}  ·  {meta.created_at}"
                    yield Button(label, id=f"session-{index}")
                if not self.sessions:
                    yield Static("No saved sessions yet.")
                yield Button("Cancel", id="session-cancel")
            yield Static(id="session-hint")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "session-cancel":
            self.dismiss(None)
            return
        self.dismiss(self._by_id.get(button_id))

    def action_cancel(self) -> None:
        self.dismiss(None)


HELP_TEXT = """Commands
  /help                     show this help
  /clear                    clear conversation history
  /compact                  compact history now
  /mode [code|chat]         switch mode
  /permissions [level]      manual | auto-safe | yolo
  /undo                     undo last checkpoint / git checkpoint
  /workflow [name|auto]     override workflow
  /skill [name]             load skill body for next message
  /attach <path>            attach image/document to next message
  /detach                   clear pending attachments
  /sessions                 open session picker
  /exit                     quit

Keys
  Enter                     send message
  Shift+Enter               newline
  Up / Down                 input history (single-line input)
  Ctrl+C                    abort running turn / clear input
  Ctrl+D                    quit
  Ctrl+S                    open session picker
"""


class HelpModal(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("enter", "close", "Close", show=False),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            yield Static(Text(HELP_TEXT), id="help-text")
            yield Button("Close", id="help-close", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
