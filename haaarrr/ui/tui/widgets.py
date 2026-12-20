"""widgets.py: Textual widgets for the haaarrr TUI."""

from __future__ import annotations

import difflib
from typing import Any

from rich.console import Group, RenderableType
from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual import events
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widgets import Static, TextArea

from haaarrr.explain import describe_tool_call, summarize_result
from haaarrr.types import ToolResultBlock, ToolUseBlock
from haaarrr.ui.tui.controller import TuiController


class UserBlock(Static):
    def __init__(self, text: str) -> None:
        self.prompt_text = text
        super().__init__(self._build(), classes="user-block")

    def _build(self) -> Text:
        out = Text()
        out.append("You\n", style="bold cyan")
        out.append(self.prompt_text)
        return out


class SystemBlock(Static):
    def __init__(self, text: str, *, error: bool = False) -> None:
        self.system_text = text
        self.is_error = error
        super().__init__(self._build(), classes="error-block" if error else "system-block")

    def _build(self) -> Text:
        out = Text()
        label = "Error" if self.is_error else "System"
        out.append(f"{label}: ", style="bold red" if self.is_error else "bold yellow")
        out.append(self.system_text, style="red" if self.is_error else "")
        return out


class AssistantBlock(Static):
    def __init__(self) -> None:
        self.reply_text = ""
        self.thinking_text = ""
        super().__init__(self._build(), classes="assistant-block")

    def _build(self) -> RenderableType:
        pieces: list[RenderableType] = []
        if self.thinking_text:
            think = Text()
            think.append("Thinking\n", style="bold dim")
            think.append(self.thinking_text, style="dim italic")
            pieces.append(think)
        if self.reply_text:
            pieces.append(RichMarkdown(self.reply_text))
        elif not self.thinking_text:
            pieces.append(Text("…", style="dim"))
        return Group(*pieces)

    def append_text(self, chunk: str) -> None:
        self.reply_text += chunk
        self.update(self._build())

    def append_thinking(self, chunk: str) -> None:
        self.thinking_text += chunk
        self.update(self._build())

    def set_text(self, text: str) -> None:
        self.reply_text = text
        self.update(self._build())


def _diff_preview(call: ToolUseBlock) -> str:
    name = call["name"]
    inp = call["input"]
    if name == "edit_file":
        old = str(inp.get("old_string") or "")
        new = str(inp.get("new_string") or "")
        diff = list(
            difflib.unified_diff(
                old.splitlines(),
                new.splitlines(),
                fromfile="before",
                tofile="after",
                lineterm="",
            )
        )
        return "\n".join(diff[:40])
    if name == "write_file":
        lines = str(inp.get("content") or "").splitlines()
        preview = "\n".join(f"+ {line}" for line in lines[:20])
        if len(lines) > 20:
            preview += f"\n… ({len(lines) - 20} more lines)"
        return preview
    return ""


class ToolCard(Static):
    def __init__(self, call: ToolUseBlock) -> None:
        self.call = call
        self.done = False
        self.is_error = False
        self.summary = ""
        self.result_preview = ""
        self.diff_text = _diff_preview(call)
        super().__init__(self._build(), classes="tool-card")

    def _build(self) -> Text:
        out = Text()
        if not self.done:
            icon = "…"
            state = "running"
            style = "bold yellow"
        elif self.is_error:
            icon = "✗"
            state = "error"
            style = "bold red"
        else:
            icon = "✓"
            state = "done"
            style = "bold green"
        out.append(f"{icon} {self.call['name']} ", style="bold cyan")
        out.append(f"({state}) ", style=style)
        out.append(describe_tool_call(self.call), style="dim")
        if self.diff_text:
            out.append("\n")
            out.append(self.diff_text, style="dim")
        if self.done and self.summary:
            out.append(f"\n→ {self.summary}", style="red" if self.is_error else "green")
        if self.result_preview and not self.is_error:
            out.append("\n")
            out.append(self.result_preview, style="dim")
        return out

    def finish(self, call: ToolUseBlock, result: ToolResultBlock) -> None:
        self.call = call
        self.done = True
        self.is_error = bool(result.get("is_error"))
        self.summary = summarize_result(call, result)
        content = str(result.get("content") or "")
        if prompt_like_content(content):
            self.result_preview = content[:1200]
        self.update(self._build())


def prompt_like_content(content: str) -> bool:
    """Keep short useful previews; avoid dumping huge outputs into the card."""
    return 0 < len(content) <= 1200


class StatusBar(Static):
    def __init__(self) -> None:
        self.status_text = "starting…"
        super().__init__(self.status_text, id="status-bar")

    def refresh_status(self, controller: TuiController) -> None:
        opts = controller.opts
        state = controller.state
        budget = controller.budget
        usage = controller.total_usage
        mode = state.mode if state is not None else "-"
        level = state.level if state is not None else "-"
        workflow = (state.workflow or "auto") if state is not None else "auto"
        session = (controller.session_id or "-")[:20]
        first = [
            f"model: {opts.model}",
            f"mode: {mode}",
            f"perms: {level}",
            f"workflow: {workflow}",
            f"session: {session}",
        ]
        if controller.busy:
            first.insert(0, "BUSY")
        second = [f"{usage.input_tokens} in", f"{usage.output_tokens} out"]
        if usage.cache_read_tokens:
            second.insert(1, f"{usage.cache_read_tokens} cached")
        if usage.cost_usd is not None:
            second.append(f"${usage.cost_usd:.4f}")
        if budget is not None and budget.max_cost_usd is not None:
            second.append(f"limit ${budget.max_cost_usd:.2f}")
        if controller.router is not None and controller.router.local_model:
            availability = "on" if controller.router.local_available else "off"
            second.append(f"local:{controller.router.local_model} ({availability})")
        sandbox = opts.agent.ctx.sandbox
        if sandbox is not None and sandbox.mode != "none":
            second.append(f"sandbox:{sandbox.mode}")
        if state is not None and state.checkpoints.git is not None and state.checkpoints.git.available:
            second.append("git-checkpoints")
        if state is not None and state.pending_attachments:
            second.append(f"attachments:{len(state.pending_attachments)}")
        self.status_text = "  ·  ".join(first) + "\n" + "  ·  ".join(second)
        self.update(Text(self.status_text))


class Transcript(VerticalScroll):
    def __init__(self) -> None:
        super().__init__(id="transcript")


class Composer(TextArea):
    class Submitted(Message):
        def __init__(self, value: str) -> None:
            self.value = value
            super().__init__()

    def __init__(self) -> None:
        super().__init__(
            id="composer",
            placeholder="Type a message…  Enter sends · Shift+Enter newline · Ctrl+C aborts",
            soft_wrap=True,
            show_line_numbers=False,
            highlight_cursor_line=False,
        )
        self._input_history: list[str] = []
        self._history_index = 0

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            value = self.text.strip()
            if value:
                self._input_history.append(value)
                self._history_index = len(self._input_history)
                self.clear()
                self.post_message(self.Submitted(value))
            return
        if event.key == "shift+enter":
            event.stop()
            event.prevent_default()
            self.insert("\n")
            return
        if event.key == "up" and "\n" not in self.text and self._input_history:
            event.stop()
            event.prevent_default()
            self._history_index = max(0, self._history_index - 1)
            self.text = self._input_history[self._history_index]
            lines = self.text.splitlines() or [""]
            self.move_cursor((len(lines) - 1, len(lines[-1])))
            return
        if event.key == "down" and "\n" not in self.text and self._input_history:
            event.stop()
            event.prevent_default()
            if self._history_index < len(self._input_history) - 1:
                self._history_index += 1
                self.text = self._input_history[self._history_index]
            else:
                self._history_index = len(self._input_history)
                self.text = ""
            lines = self.text.splitlines() or [""]
            self.move_cursor((len(lines) - 1, len(lines[-1])))
            return
        await super()._on_key(event)
