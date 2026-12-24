"""panels.py: sidebar panels for files, usage and activity in the TUI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widgets import Static

from haaarrr.agent.compaction import estimate_tokens
from haaarrr.types import ToolUseBlock
from haaarrr.ui.tui.controller import TuiController
from haaarrr.ui.tui.git_status import GitSummary, git_summary
from haaarrr.ui.tui.theme import widget_palette

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    ".haaarrr",
    "dist",
    "build",
    "target",
    ".next",
    ".idea",
    ".vscode",
    ".tox",
    "coverage",
}


def _fit_tree_line(text: str, width: int) -> str:
    """Keep each tree entry on one visual line so click rows stay aligned."""
    if width <= 0 or len(text) <= width:
        return text
    if width == 1:
        return "…"
    return text[: width - 1] + "…"


@dataclass
class _TreeLine:
    text: str
    path: str | None = None
    is_dir: bool = False
    collapsed: bool = False


def build_tree_lines(
    root: Path,
    max_entries: int = 200,
    max_depth: int = 4,
    collapsed: set[str] | None = None,
) -> list[_TreeLine]:
    collapsed_dirs = collapsed or set()
    root_collapsed = "" in collapsed_dirs
    root_marker = "▸ " if root_collapsed else "▾ "
    lines: list[_TreeLine] = [
        _TreeLine(f"{root_marker}{root.name or str(root)}/", "", True, root_collapsed)
    ]
    if root_collapsed:
        return lines
    count = 0

    def walk(directory: Path, prefix: str, depth: int) -> None:
        nonlocal count
        try:
            children = sorted(
                directory.iterdir(),
                key=lambda path: (not path.is_dir(), path.name.lower()),
            )
        except OSError:
            return
        children = [
            child
            for child in children
            if not (child.is_dir() and child.name in IGNORED_DIRS)
        ]
        for index, child in enumerate(children):
            if count >= max_entries:
                return
            last = index == len(children) - 1
            connector = "└── " if last else "├── "
            try:
                rel = child.relative_to(root).as_posix()
            except ValueError:
                rel = child.name
            if child.is_dir():
                is_collapsed = rel in collapsed_dirs
                suffix = "/"
                marker = "▸ " if is_collapsed else "▾ "
                lines.append(
                    _TreeLine(
                        f"{prefix}{connector}{marker}{child.name}{suffix}",
                        rel,
                        True,
                        is_collapsed,
                    )
                )
                count += 1
                if depth < max_depth and not is_collapsed:
                    walk(child, prefix + ("    " if last else "│   "), depth + 1)
            else:
                lines.append(_TreeLine(f"{prefix}{connector}{child.name}", rel, False))
                count += 1

    walk(root, "", 0)
    if count >= max_entries:
        lines.append(_TreeLine(f"... ({max_entries}+ entries, tree truncated)", None, False))
    return lines


class FilesPanel(Static):
    """Project file tree with collapsible directories, file opening and trace markers."""

    class FileOpenRequested(Message):
        def __init__(self, path: str) -> None:
            self.path = path
            super().__init__()

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()
        self.touched: dict[str, set[str]] = {}
        self.collapsed: set[str] = set()
        self._lines = build_tree_lines(self.root, collapsed=self.collapsed)
        self._clip_width = 0
        self.tree_text = "Files\n  (no files)"
        super().__init__(self._make_render(), classes="sidebar-panel", id="files-panel")

    def _content_width(self) -> int:
        try:
            width = self.content_region.width
        except Exception:
            width = 0
        return max(0, width)

    def _make_render(self) -> Text:
        palette = widget_palette(self)
        width = self._content_width()
        self._clip_width = width
        out = Text()
        out.append("Files\n", style=f"bold {palette.title_color}")
        plain: list[str] = ["Files"]
        for line in self._lines:
            if line.is_dir:
                style = f"bold {palette.accent}" if line.collapsed else f"bold {palette.dir_color}"
                out.append(_fit_tree_line(line.text, width) + "\n", style=style)
                plain.append(line.text)
                continue
            actions = sorted(self.touched.get(line.path or "", set()))
            if actions:
                suffix = f"  [{'/'.join(actions)}]"
                display = _fit_tree_line(line.text + suffix, width)
                if display.startswith(line.text):
                    out.append(line.text, style=f"bold {palette.success}")
                    out.append(
                        display[len(line.text):] + "\n",
                        style=f"bold {palette.trace_color}",
                    )
                else:
                    out.append(
                        display + "\n", style=f"bold {palette.success}"
                    )
                plain.append(line.text + suffix)
            else:
                out.append(_fit_tree_line(line.text, width) + "\n", style=palette.text)
                plain.append(line.text)
        if len(self._lines) == 1:
            out.append("  (empty project)\n", style=f"dim {palette.muted}")
            plain.append("  (empty project)")
        self.tree_text = "\n".join(plain)
        return out

    def on_mount(self) -> None:
        self.refresh_files()

    def on_resize(self, event: events.Resize) -> None:
        if event.size.width and self._content_width() != self._clip_width:
            self.refresh_files()

    def refresh_files(self) -> None:
        self.update(self._make_render())

    def refresh_tree(self) -> None:
        self._lines = build_tree_lines(
            self.root, collapsed=self.collapsed
        )
        self.refresh_files()

    def refresh_theme(self) -> None:
        self.refresh_files()

    def toggle_dir(self, path: str) -> None:
        if path in self.collapsed:
            self.collapsed.remove(path)
        else:
            self.collapsed.add(path)
        self.refresh_tree()

    def on_click(self, event: events.Click) -> None:
        if event.button != 1:
            return
        line_index = event.screen_y - self.content_region.y
        if line_index <= 0:
            return
        entry_index = line_index - 1
        if entry_index >= len(self._lines):
            return
        line = self._lines[entry_index]
        if line.is_dir:
            event.stop()
            self.toggle_dir(line.path or "")
        elif line.path:
            event.stop()
            self.post_message(self.FileOpenRequested(line.path))

    def mark_path(self, path: str, action: str) -> None:
        if not path:
            return
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        try:
            rel = candidate.resolve().relative_to(self.root).as_posix()
        except (OSError, ValueError):
            rel = path
        self.touched.setdefault(rel, set()).add(action)
        self.refresh_files()

    def mark_call(self, call: ToolUseBlock) -> None:
        actions = {"read_file": "R", "write_file": "W", "edit_file": "E"}
        action = actions.get(call["name"])
        if action is None:
            return
        path = str(call["input"].get("path") or "")
        self.mark_path(path, action)


def _clip(text: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    return text[: max(0, width - 1)] + "…"


class GitPanel(Static):
    """Compact repo, branch and working-tree summary for the sidebar."""

    def __init__(self, cwd: str) -> None:
        self.cwd = cwd
        self.summary = GitSummary()
        self.summary_text = "git"
        super().__init__("", classes="sidebar-panel", id="git-panel")

    def on_mount(self) -> None:
        self.refresh_git()

    def on_resize(self, event: events.Resize) -> None:
        self._render_summary()

    def refresh_git(self) -> None:
        self.summary = git_summary(self.cwd)
        self._render_summary()

    def refresh_theme(self) -> None:
        self.refresh_git()

    def _render_summary(self) -> None:
        palette = widget_palette(self)
        summary = self.summary
        width = self.content_region.width or self.size.width or 30
        out = Text()
        if not summary.available:
            out.append("git  ", style=f"bold {palette.muted}")
            out.append("no repository", style=f"dim {palette.muted}")
            self.summary_text = "git  no repository"
            self.update(out)
            return

        repo_label = "repo: "
        repo_name = _clip(summary.repo or "?", max(0, width - len(repo_label)))
        out.append(repo_label, style=f"bold {palette.muted}")
        out.append(repo_name, style=f"bold {palette.primary}")
        plain = [repo_label + repo_name]

        branch = f"@{summary.branch}" if summary.detached else (summary.branch or "?")
        status = "clean" if summary.changed == 0 else f"{summary.changed} changed"
        status_color = palette.success if summary.changed == 0 else palette.warning
        branch_label = "branch: "
        suffix = f" · {status}"
        branch_width = width - len(branch_label)
        if branch_width >= len(branch) + len(suffix):
            shown_branch = branch
            inline_status = True
        elif branch_width >= 6 + len(suffix):
            shown_branch = _clip(branch, branch_width - len(suffix))
            inline_status = True
        else:
            shown_branch = _clip(branch, branch_width)
            inline_status = False
        out.append("\n" + branch_label, style=f"bold {palette.muted}")
        out.append(shown_branch, style=f"bold {palette.accent}")
        plain.append(branch_label + shown_branch)
        if inline_status:
            out.append(" · ", style=f"dim {palette.muted}")
            out.append(status, style=f"bold {status_color}")
            plain[-1] += suffix
        elif len(status) <= width:
            out.append("\n  " + status, style=f"bold {status_color}")
            plain.append("  " + status)
        self.summary_text = "\n".join(plain)
        self.update(out)


def usage_detail_lines(controller: TuiController) -> list[str]:
    usage = controller.total_usage
    budget = controller.budget
    context_tokens = estimate_tokens(controller.history)
    max_context = controller.context_window or 0
    pct = (context_tokens / max_context * 100.0) if max_context else 0.0
    cost = f"${usage.cost_usd:.4f}" if usage.cost_usd is not None else "-"
    lines = [
        "Usage",
        f"  input: {usage.input_tokens:,}",
        f"  output: {usage.output_tokens:,}",
        "  total tokens: "
        f"{usage.input_tokens + usage.output_tokens:,}",
        f"  cache read: {(usage.cache_read_tokens or 0):,}",
        f"  cache write: {(usage.cache_write_tokens or 0):,}",
        f"  cost: {cost}",
    ]
    if budget is not None and budget.max_cost_usd is not None:
        spent = budget.used.cost_usd or 0.0
        lines.append(f"  budget: ${spent:.4f} / ${budget.max_cost_usd:.2f}")
    elif budget is not None and budget.max_tokens is not None:
        used = budget.used.input_tokens + budget.used.output_tokens
        lines.append(f"  token limit: {used:,} / {budget.max_tokens:,}")
    else:
        lines.append("  budget: no limit")
    lines.append(f"  context: {context_tokens:,} / {max_context:,} ({pct:.1f}%)")
    return lines


def usage_summary_text(controller: TuiController) -> str:
    usage = controller.total_usage
    context_tokens = estimate_tokens(controller.history)
    max_context = controller.context_window or 0
    pct = (context_tokens / max_context * 100.0) if max_context else 0.0
    cost = usage.cost_usd if usage.cost_usd is not None else 0.0
    return f"cost: ${cost:.4f}  ·  context: {pct:.1f}% ({context_tokens:,}/{max_context:,})"


def activity_summary_text(controller: TuiController) -> str:
    active_names = sorted(set(controller.activity.active_tools.values()))
    tools = ", ".join(active_names) if active_names else "none"
    main_state = "busy" if controller.busy else "idle"
    agents = f"main {main_state}"
    tree = controller.opts.agent_tree
    if tree is not None:
        running = [node for node in tree.nodes if node.status == "running"]
        if running:
            names = ", ".join(node.name for node in running[:3])
            if len(running) > 3:
                names += f" +{len(running) - 3}"
            agents += f" · subagents {len(running)}: {names}"
    return f"tools: {tools}  ·  agents: {agents}"


class UsagePanel(Static):
    """Session token, cache, cost, budget and context usage summary."""

    def __init__(
        self,
        *,
        id: str = "usage-panel",
        classes: str = "sidebar-panel",
    ) -> None:
        self.usage_text = "Usage"
        super().__init__(self.usage_text, classes=classes, id=id)

    def refresh_usage(self, controller: TuiController) -> None:
        palette = widget_palette(self)
        lines = usage_detail_lines(controller)
        self.usage_text = "\n".join(lines)
        out = Text()
        for line in lines[1:]:
            label, sep, value = line.strip().partition(":")
            if sep:
                out.append("  ")
                out.append(label + ":", style=f"bold {palette.muted}")
                out.append(" " + value + "\n", style=palette.text)
            else:
                out.append(line + "\n", style=palette.text)
        self.update(out)


class ActivityPanel(Static):
    """Tools, skill and hook summary used in the detailed activity modal."""

    def __init__(
        self,
        *,
        id: str = "activity-panel",
        classes: str = "sidebar-panel",
    ) -> None:
        self.activity_text = "Activity"
        super().__init__(self.activity_text, classes=classes, id=id)

    def refresh_activity(
        self,
        controller: TuiController,
        *,
        active_tools: dict[str, str] | None = None,
        tool_counts: dict[str, int] | None = None,
        skills_used: list[str] | None = None,
    ) -> None:
        palette = widget_palette(self)
        activity = controller.activity
        active_tools = activity.active_tools if active_tools is None else active_tools
        tool_counts = activity.tool_counts if tool_counts is None else tool_counts
        skills_used = activity.skills_used if skills_used is None else skills_used
        state = controller.state
        lines: list[str] = ["Activity"]
        out = Text()

        def add(line: str, style: str = "") -> None:
            lines.append(line)
            out.append(line + "\n", style=style)

        add("Tools", style=f"bold {palette.accent}")
        if active_tools:
            names = ", ".join(sorted(set(active_tools.values())))
            add(f"  active: {names}", style=f"bold {palette.warning}")
        else:
            add("  active: none", style=f"dim {palette.muted}")
        if tool_counts:
            used = ", ".join(
                f"{name} x{count}" for name, count in sorted(tool_counts.items())
            )
            add(f"  used: {used}", style=palette.text)
        else:
            add("  used: none", style=f"dim {palette.muted}")

        add("", style="")
        add("Skills", style=f"bold {palette.accent}")
        if state is not None and state.pending_skill:
            add(
                f"  pending: {state.pending_skill}",
                style=f"bold {palette.warning}",
            )
        else:
            add("  pending: none", style=f"dim {palette.muted}")
        if skills_used:
            ordered = list(dict.fromkeys(skills_used))
            add("  used: " + ", ".join(ordered), style=palette.text)
        else:
            add("  used: none", style=f"dim {palette.muted}")
        available = len(state.skills) if state is not None else 0
        add(f"  available: {available}", style=palette.text)

        add("", style="")
        hooks_on = controller.agent.hooks is not None
        add(
            f"Hooks: {'on' if hooks_on else 'off'}",
            style=f"bold {palette.accent}",
        )

        self.activity_text = "\n".join(lines)
        self.update(out)


class UsageChip(Static):
    """Compact clickable bottom widget showing cost and context usage."""

    class Clicked(Message):
        pass

    def __init__(self) -> None:
        self.summary_text = "Usage"
        super().__init__(self.summary_text, classes="usage-chip", id="usage-chip")

    def refresh_usage(self, controller: TuiController) -> None:
        palette = widget_palette(self)
        summary = usage_summary_text(controller)
        self.summary_text = f"Usage  {summary}"
        out = Text()
        out.append("Usage", style=f"bold {palette.success}")
        out.append(f"  {summary}", style=palette.text)
        self.update(out)

    def on_click(self, event: events.Click) -> None:
        if event.button == 1:
            event.stop()
            self.post_message(self.Clicked())

    def refresh_theme(self) -> None:
        if self.summary_text.startswith("Usage  "):
            palette = widget_palette(self)
            out = Text()
            out.append("Usage", style=f"bold {palette.success}")
            out.append("  " + self.summary_text[len("Usage  "):], style=palette.text)
            self.update(out)


class ActivityChip(Static):
    """Compact clickable bottom widget showing active tools and agents."""

    class Clicked(Message):
        pass

    def __init__(self) -> None:
        self.summary_text = "Activity"
        super().__init__(self.summary_text, classes="activity-chip", id="activity-chip")

    def refresh_activity(self, controller: TuiController) -> None:
        palette = widget_palette(self)
        summary = activity_summary_text(controller)
        self.summary_text = f"Activity  {summary}"
        out = Text()
        out.append("Activity", style=f"bold {palette.accent}")
        out.append(f"  {summary}", style=palette.text)
        self.update(out)

    def on_click(self, event: events.Click) -> None:
        if event.button == 1:
            event.stop()
            self.post_message(self.Clicked())

    def refresh_theme(self) -> None:
        if self.summary_text.startswith("Activity  "):
            palette = widget_palette(self)
            out = Text()
            out.append("Activity", style=f"bold {palette.accent}")
            out.append("  " + self.summary_text[len("Activity  "):], style=palette.text)
            self.update(out)


class WorkflowLog(VerticalScroll):
    """Dedicated scrolling log for tool calls, workflow steps and turn notices."""

    max_blocks: int = 200

    def __init__(self) -> None:
        super().__init__(id="workflow-panel", classes="workflow-panel")

    def compose(self) -> ComposeResult:
        yield Static("Workflow", id="workflow-title", classes="workflow-title")

    def on_mount(self) -> None:
        self._refresh_title()

    def _refresh_title(self) -> None:
        palette = widget_palette(self)
        self.query_one("#workflow-title", Static).update(
            Text("Workflow", style=f"bold {palette.accent}")
        )

    def refresh_theme(self) -> None:
        self._refresh_title()
        for child in self.children:
            if child.id == "workflow-title":
                continue
            refresh = getattr(child, "refresh_theme", None)
            if callable(refresh):
                refresh()

    async def add_block(self, widget: Static) -> None:
        await self.mount(widget)
        blocks = [child for child in self.children if child.id != "workflow-title"]
        excess = len(blocks) - self.max_blocks
        if excess > 0:
            for old in blocks[:excess]:
                await old.remove()
        self.scroll_end(animate=False)
