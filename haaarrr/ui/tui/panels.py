"""panels.py: sidebar panels for files, usage and activity in the TUI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual.widgets import Static

from haaarrr.agent.compaction import estimate_tokens
from haaarrr.types import ToolUseBlock
from haaarrr.ui.tui.controller import TuiController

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


@dataclass
class _TreeLine:
    text: str
    path: str | None = None
    is_dir: bool = False


def build_tree_lines(root: Path, max_entries: int = 200, max_depth: int = 4) -> list[_TreeLine]:
    lines: list[_TreeLine] = [_TreeLine(f"{root.name or str(root)}/", None, True)]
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
            suffix = "/" if child.is_dir() else ""
            try:
                rel = child.relative_to(root).as_posix()
            except ValueError:
                rel = child.name
            lines.append(_TreeLine(f"{prefix}{connector}{child.name}{suffix}", rel, child.is_dir()))
            count += 1
            if child.is_dir() and depth < max_depth:
                walk(child, prefix + ("    " if last else "│   "), depth + 1)

    walk(root, "", 0)
    if count >= max_entries:
        lines.append(_TreeLine(f"... ({max_entries}+ entries, tree truncated)", None, False))
    return lines


class FilesPanel(Static):
    """Project file tree with file-trace annotations for read/write/edit calls."""

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()
        self.touched: dict[str, set[str]] = {}
        self._lines = build_tree_lines(self.root)
        self.tree_text = "Files\n  (no files)"
        super().__init__(self._make_render(), classes="sidebar-panel")

    def _make_render(self) -> Text:
        out = Text()
        out.append("Files\n", style="bold cyan")
        plain: list[str] = ["Files"]
        for line in self._lines:
            if line.is_dir:
                out.append(line.text + "\n", style="bold blue")
                plain.append(line.text)
                continue
            actions = sorted(self.touched.get(line.path or "", set()))
            if actions:
                suffix = f"  [{'/'.join(actions)}]"
                out.append(line.text, style="bold green")
                out.append(suffix + "\n", style="bold yellow")
                plain.append(line.text + suffix)
            else:
                out.append(line.text + "\n", style="dim")
                plain.append(line.text)
        if len(self._lines) == 1:
            out.append("  (empty project)\n", style="dim")
            plain.append("  (empty project)")
        self.tree_text = "\n".join(plain)
        return out

    def refresh_files(self) -> None:
        self.update(self._make_render())

    def refresh_tree(self) -> None:
        self._lines = build_tree_lines(self.root)
        self.refresh_files()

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


class UsagePanel(Static):
    """Session token, cache, cost, budget and context usage summary."""

    def __init__(self) -> None:
        self.usage_text = "Usage"
        super().__init__(self.usage_text, classes="sidebar-panel")

    def refresh_usage(self, controller: TuiController) -> None:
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
            f"  total tokens: {usage.input_tokens + usage.output_tokens:,}",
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
        self.usage_text = "\n".join(lines)
        out = Text()
        out.append("Usage\n", style="bold cyan")
        for line in lines[1:]:
            out.append(line + "\n")
        self.update(out)


class ActivityPanel(Static):
    """Active agents/subagents, tool usage and skill usage summary."""

    def __init__(self) -> None:
        self.activity_text = "Activity"
        super().__init__(self.activity_text, classes="sidebar-panel")

    def refresh_activity(
        self,
        controller: TuiController,
        *,
        active_tools: dict[str, str],
        tool_counts: dict[str, int],
        skills_used: list[str],
    ) -> None:
        state = controller.state
        lines = ["Activity", "Agents"]
        busy = controller.busy
        lines.append(f"  main: {'busy' if busy else 'idle'}")
        tree = controller.opts.agent_tree
        subagent_lines: list[str] = []
        if tree is not None and tree.nodes:
            def walk(node_id: int, indent: int) -> None:
                node = tree.get(node_id)
                subagent_lines.append(
                    f"{'  ' * (indent + 1)}{node.name} [{node.role}/{node.tier}] {node.status} ${node.cost_usd:.4f}"
                )
                for child in tree.children_of(node_id):
                    walk(child.id, indent + 1)

            for root in tree.roots():
                walk(root.id, 1)
        if subagent_lines:
            lines.extend(subagent_lines)
        else:
            lines.append("  subagents: none")

        lines.append("Tools")
        if active_tools:
            names = ", ".join(sorted(set(active_tools.values())))
            lines.append(f"  active: {names}")
        else:
            lines.append("  active: none")
        if tool_counts:
            used = ", ".join(f"{name} x{count}" for name, count in sorted(tool_counts.items()))
            lines.append(f"  used: {used}")
        else:
            lines.append("  used: none")

        lines.append("Skills")
        if state is not None and state.pending_skill:
            lines.append(f"  pending: {state.pending_skill}")
        if skills_used:
            ordered = list(dict.fromkeys(skills_used))
            lines.append("  used: " + ", ".join(ordered))
        else:
            lines.append("  used: none")
        if state is not None and state.skills:
            lines.append(f"  available: {len(state.skills)}")
        hooks_on = controller.agent.hooks is not None
        lines.append(f"Hooks: {'on' if hooks_on else 'off'}")

        self.activity_text = "\n".join(lines)
        out = Text()
        out.append("Activity\n", style="bold cyan")
        for line in lines[1:]:
            if line in ("Agents", "Tools", "Skills") or line.startswith("Hooks:"):
                out.append(line + "\n", style="bold yellow")
            else:
                out.append(line + "\n")
        self.update(out)
