"""widgets.py: Textual widgets for the haaarrr TUI."""

from __future__ import annotations

import difflib
import time
from collections.abc import Callable
from typing import Any

from rich.console import Group, RenderableType
from rich.markdown import Markdown as RichMarkdown
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Static, TextArea

from haaarrr.explain import describe_tool_call, summarize_result
from haaarrr.types import ToolResultBlock, ToolUseBlock
from haaarrr.ui.tui.banner import WelcomePanel
from haaarrr.ui.tui.controller import TuiController
from haaarrr.ui.tui.theme import TuiPalette, palette_for, widget_palette


def current_palette(widget: Widget) -> TuiPalette:
    return widget_palette(widget)


class UserBlock(Static):
    def __init__(self, text: str) -> None:
        self.prompt_text = text
        super().__init__(self._build(), classes="user-block")

    def _build(self) -> Text:
        palette = current_palette(self)
        out = Text()
        out.append("You\n", style=f"bold {palette.primary}")
        out.append(self.prompt_text, style=palette.text)
        return out

    def on_mount(self) -> None:
        self.update(self._build())

    def refresh_theme(self) -> None:
        self.update(self._build())


class SystemBlock(Static):
    def __init__(self, text: str, *, error: bool = False) -> None:
        self.system_text = text
        self.is_error = error
        super().__init__(self._build(), classes="error-block" if error else "system-block")

    def _build(self) -> Text:
        palette = current_palette(self)
        out = Text()
        label = "Error" if self.is_error else "System"
        out.append(
            f"{label}: ",
            style=f"bold {palette.error if self.is_error else palette.system_color}",
        )
        out.append(
            self.system_text,
            style=palette.error if self.is_error else palette.text,
        )
        return out

    def on_mount(self) -> None:
        self.update(self._build())

    def refresh_theme(self) -> None:
        self.update(self._build())


class WorkflowPrompt(Static):
    def __init__(self, text: str) -> None:
        self.prompt_text = text
        super().__init__(self._build(), classes="workflow-prompt")

    def _build(self) -> Text:
        palette = current_palette(self)
        out = Text()
        out.append("▶ ", style=f"bold {palette.accent}")
        out.append(self.prompt_text, style=f"bold {palette.primary}")
        return out

    def on_mount(self) -> None:
        self.update(self._build())

    def refresh_theme(self) -> None:
        self.update(self._build())


class AssistantBlock(Static):
    RENDER_INTERVAL = 0.05

    def __init__(self) -> None:
        self.reply_text = ""
        self.thinking_text = ""
        self._break_pending = False
        self._dirty = True
        self._last_render = 0.0
        self._render_timer: Any = None
        super().__init__(self._build(), classes="assistant-block")

    def _build(self) -> RenderableType:
        palette = current_palette(self)
        pieces: list[RenderableType] = []
        if self.thinking_text:
            think = Text()
            think.append("Thinking\n", style=f"bold dim {palette.muted}")
            think.append(self.thinking_text, style=f"dim italic {palette.muted}")
            pieces.append(think)
        if self.reply_text:
            pieces.append(RichMarkdown(self.reply_text))
        elif not self.thinking_text:
            pieces.append(Text("…", style=f"dim {palette.muted}"))
        return Group(*pieces)

    def _schedule_render(self) -> None:
        self._dirty = True
        now = time.monotonic()
        if not self.is_mounted or now - self._last_render >= self.RENDER_INTERVAL:
            self.flush_render()
        elif self._render_timer is None:
            self._render_timer = self.set_timer(self.RENDER_INTERVAL, self.flush_render)

    def flush_render(self) -> None:
        self._render_timer = None
        if not self._dirty:
            return
        self._dirty = False
        self._last_render = time.monotonic()
        self.update(self._build())

    def break_paragraph(self) -> None:
        """Start the next text on a new paragraph (a tool call came in between)."""
        self._break_pending = bool(self.reply_text)

    def append_text(self, chunk: str) -> None:
        if self._break_pending and chunk:
            self.reply_text = self.reply_text.rstrip() + "\n\n"
            chunk = chunk.lstrip("\n")
            self._break_pending = False
        self.reply_text += chunk
        self._schedule_render()

    def append_thinking(self, chunk: str) -> None:
        self.thinking_text += chunk
        self._schedule_render()

    def set_text(self, text: str) -> None:
        self.reply_text = text
        self._dirty = True
        self.flush_render()

    def refresh_theme(self) -> None:
        self._dirty = True
        self.flush_render()


class ThinkingBlock(Static):
    RENDER_INTERVAL = 0.05

    def __init__(self) -> None:
        self.thinking_text = ""
        self._dirty = True
        self._last_render = 0.0
        self._render_timer: Any = None
        super().__init__(self._build(), classes="workflow-thinking")

    def _build(self) -> Text:
        palette = current_palette(self)
        out = Text()
        out.append("Thinking\n", style=f"bold dim {palette.muted}")
        out.append(self.thinking_text, style=f"dim italic {palette.muted}")
        return out

    def _schedule_render(self) -> None:
        self._dirty = True
        now = time.monotonic()
        if not self.is_mounted or now - self._last_render >= self.RENDER_INTERVAL:
            self.flush_render()
        elif self._render_timer is None:
            self._render_timer = self.set_timer(self.RENDER_INTERVAL, self.flush_render)

    def flush_render(self) -> None:
        self._render_timer = None
        if not self._dirty:
            return
        self._dirty = False
        self._last_render = time.monotonic()
        self.update(self._build())

    def append_thinking(self, chunk: str) -> None:
        self.thinking_text += chunk
        self._schedule_render()

    def refresh_theme(self) -> None:
        self._dirty = True
        self.flush_render()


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
        palette = current_palette(self)
        out = Text()
        if not self.done:
            icon = "…"
            state = "running"
            style = f"bold {palette.warning}"
        elif self.is_error:
            icon = "✗"
            state = "error"
            style = f"bold {palette.error}"
        else:
            icon = "✓"
            state = "done"
            style = f"bold {palette.success}"
        out.append(f"{icon} {self.call['name']} ", style=f"bold {palette.primary}")
        out.append(f"({state}) ", style=style)
        out.append(describe_tool_call(self.call), style=f"dim {palette.muted}")
        if self.diff_text:
            out.append("\n")
            out.append(self.diff_text, style=f"dim {palette.muted}")
        if self.done and self.summary:
            out.append(
                f"\n→ {self.summary}",
                style=palette.error if self.is_error else palette.success,
            )
        if self.result_preview and not self.is_error:
            out.append("\n")
            out.append(self.result_preview, style=f"dim {palette.muted}")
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

    def refresh_theme(self) -> None:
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
        second: list[str] = []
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
        if second:
            self.status_text = "  ·  ".join(first) + "\n" + "  ·  ".join(second)
        else:
            self.status_text = "  ·  ".join(first)
        palette = current_palette(self)
        out = Text()
        first_line, _, second_line = self.status_text.partition("\n")
        out.append(first_line, style=palette.text)
        if second_line:
            out.append("\n" + second_line, style=palette.muted)
        self.update(out)


class SlashHints(Static):
    """Inline suggestion list for slash commands and skills."""

    def __init__(self) -> None:
        super().__init__("", id="slash-hints")
        self.display = False

    def set_hints(self, hints: list[tuple[str, str]]) -> None:
        palette = current_palette(self)
        if not hints:
            self.update("")
            self.display = False
            return
        out = Text()
        for usage, description in hints[:8]:
            out.append(f"  {usage}", style=f"bold {palette.primary}")
            out.append(f"  {description}\n", style=palette.muted)
        self.update(out)
        self.display = True


class Transcript(VerticalScroll):
    max_blocks: int = 200

    def __init__(self) -> None:
        super().__init__(id="transcript")

    def compose(self) -> ComposeResult:
        yield WelcomePanel()

    async def add_block(self, widget: Widget) -> None:
        if not isinstance(widget, SystemBlock):
            welcome = self.query(WelcomePanel)
            if welcome:
                await welcome.first().remove()
        await self.mount(widget)
        blocks = list(self.children)
        excess = len(blocks) - self.max_blocks
        if excess <= 0:
            return
        current = getattr(self.app, "current_assistant", None)
        for old in blocks:
            if excess <= 0:
                break
            if old is current:
                continue
            await old.remove()
            excess -= 1

    def scroll_page(self, direction: int) -> None:
        if direction > 0:
            self.scroll_page_down(animate=False)
        else:
            self.scroll_page_up(animate=False)

    def find_matches(self, query: str) -> list[Widget]:
        needle = query.strip().lower()
        if not needle:
            return []
        matches: list[Widget] = []
        for child in self.children:
            parts: list[str] = []
            for attr in (
                "prompt_text",
                "system_text",
                "reply_text",
                "thinking_text",
                "summary",
                "result_preview",
                "diff_text",
            ):
                value = getattr(child, attr, None)
                if isinstance(value, str):
                    parts.append(value)
            call = getattr(child, "call", None)
            if isinstance(call, dict):
                parts.append(str(call.get("name", "")))
                parts.append(str(call.get("input", "")))
            if needle in "\n".join(parts).lower():
                matches.append(child)
        return matches


class Composer(TextArea):
    class Submitted(Message):
        def __init__(self, value: str) -> None:
            self.value = value
            super().__init__()

    def __init__(self) -> None:
        super().__init__(
            id="composer",
            placeholder="Type a message or /command…  Enter sends · Shift+Enter newline · Tab completes",
            soft_wrap=True,
            show_line_numbers=False,
            highlight_cursor_line=False,
        )
        self._input_history: list[str] = []
        self._history_index = 0
        self.tab_completer: Callable[[str], str | None] | None = None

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
        if event.key == "tab" and self.tab_completer is not None:
            completed = self.tab_completer(self.text)
            if completed is not None and completed != self.text:
                event.stop()
                event.prevent_default()
                self.text = completed
                lines = self.text.splitlines() or [""]
                self.move_cursor((len(lines) - 1, len(lines[-1])))
                return
        row, _ = self.cursor_location
        line_count = len(self.text.splitlines() or [""])
        if event.key == "up" and row == 0 and self._input_history:
            event.stop()
            event.prevent_default()
            self._history_index = max(0, self._history_index - 1)
            self._set_history_text(self._input_history[self._history_index])
            return
        if event.key == "down" and row >= line_count - 1 and self._input_history:
            event.stop()
            event.prevent_default()
            if self._history_index < len(self._input_history) - 1:
                self._history_index += 1
                self._set_history_text(self._input_history[self._history_index])
            else:
                self._history_index = len(self._input_history)
                self.text = ""
            return
        await super()._on_key(event)

    def _set_history_text(self, text: str) -> None:
        self.text = text
        lines = self.text.splitlines() or [""]
        self.move_cursor((len(lines) - 1, len(lines[-1])))
