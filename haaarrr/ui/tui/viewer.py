"""viewer.py: file loading, syntax highlighting, folding and outline models for the TUI viewer."""

from __future__ import annotations

import ast
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pygments import lex  # type: ignore[import-untyped]
from pygments.lexers import TextLexer, get_lexer_by_name  # type: ignore[import-untyped]
from pygments.styles import get_style_by_name  # type: ignore[import-untyped]
from pygments.util import ClassNotFound  # type: ignore[import-untyped]
from rich.console import Group, RenderableType
from rich.markdown import Markdown as RichMarkdown
from rich.syntax import Syntax
from rich.text import Text

from haaarrr.ui.tui.git_status import GitLineState, file_line_status

MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdx"}
LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "jsx",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".jsonc": "json",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".rs": "rust",
    ".go": "go",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".java": "java",
    ".rb": "ruby",
    ".sql": "sql",
    ".css": "css",
    ".html": "html",
    ".xml": "xml",
    ".ini": "ini",
    ".cfg": "ini",
    ".env": "ini",
    ".txt": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".mdx": "markdown",
}
BRACE_LANGUAGES = {
    "javascript",
    "jsx",
    "typescript",
    "tsx",
    "go",
    "rust",
    "c",
    "cpp",
    "java",
    "csharp",
    "css",
    "sql",
}
MAX_PREVIEW_BYTES = 400_000
MAX_VIEWER_LINES = 3000


@dataclass
class FoldRange:
    start_line: int
    end_line: int
    kind: str
    label: str


@dataclass
class OutlineItem:
    label: str
    kind: str
    line: int


@dataclass
class TabState:
    path: str
    kind: str  # code | markdown | binary | error
    language: str
    text: str = ""
    lines: list[str] = field(default_factory=list)
    line_count: int = 0
    total_size: int = 0
    truncated: bool = False
    error: str | None = None
    fold_ranges: list[FoldRange] = field(default_factory=list)
    outline: list[OutlineItem] = field(default_factory=list)
    collapsed: set[int] = field(default_factory=set)
    highlighted: list[Text] | None = None
    highlight_dark: bool | None = None
    scroll_y: float = 0.0
    search_query: str = ""
    search_matches: list[int] = field(default_factory=list)
    current_match: int = -1
    git: GitLineState = field(default_factory=GitLineState)

    @property
    def basename(self) -> str:
        return Path(self.path).name or self.path


@dataclass
class ViewerWorkspace:
    root: Path
    tabs: list[TabState] = field(default_factory=list)
    active_index: int = 0
    density: int = 1  # 0 compact, 1 normal, 2 comfortable
    wrap: bool = False
    show_line_numbers: bool = True

    @property
    def active(self) -> TabState | None:
        if not self.tabs:
            return None
        self.active_index = max(0, min(self.active_index, len(self.tabs) - 1))
        return self.tabs[self.active_index]

    def find_path(self, path: str) -> int | None:
        normalized = Path(path).as_posix()
        for index, tab in enumerate(self.tabs):
            if Path(tab.path).as_posix() == normalized:
                return index
        return None

    def open(self, path: str, *, dark: bool = True) -> int:
        existing = self.find_path(path)
        if existing is not None:
            self.active_index = existing
            return existing
        tab = load_tab(self.root, path, dark=dark)
        self.tabs.append(tab)
        self.active_index = len(self.tabs) - 1
        return self.active_index

    def close(self, index: int) -> bool:
        if index < 0 or index >= len(self.tabs):
            return bool(self.tabs)
        self.tabs.pop(index)
        if not self.tabs:
            self.active_index = 0
            return False
        if self.active_index >= len(self.tabs):
            self.active_index = len(self.tabs) - 1
        elif index < self.active_index:
            self.active_index -= 1
        return True

    def reload_active(self, *, dark: bool = True) -> None:
        tab = self.active
        if tab is None:
            return
        fresh = load_tab(self.root, tab.path, dark=dark)
        fresh.collapsed = set(tab.collapsed)
        fresh.search_query = tab.search_query
        fresh.scroll_y = tab.scroll_y
        self.tabs[self.active_index] = fresh


def language_for_path(path: Path) -> str | None:
    return LANGUAGE_BY_SUFFIX.get(path.suffix.lower())


def load_tab(root: Path | str, rel: str, *, dark: bool = True) -> TabState:
    base = Path(root).resolve()
    target = (base / rel).resolve()
    normalized = Path(rel).as_posix()
    try:
        target.relative_to(base)
    except ValueError:
        return TabState(
            path=normalized,
            kind="error",
            language="text",
            error="Path is outside the project root.",
            lines=["Path is outside the project root."],
            line_count=1,
        )

    if not target.exists():
        message = f"File not found: {rel}"
        return TabState(
            path=normalized,
            kind="error",
            language="text",
            error=message,
            lines=[message],
            line_count=1,
        )
    if target.is_dir():
        message = f"{rel} is a directory."
        return TabState(
            path=normalized,
            kind="error",
            language="text",
            error=message,
            lines=[message],
            line_count=1,
        )
    try:
        raw = target.read_bytes()
    except OSError as e:
        message = f"Could not read {rel}: {e}"
        return TabState(
            path=normalized,
            kind="error",
            language="text",
            error=message,
            lines=[message],
            line_count=1,
        )

    suffix = target.suffix.lower()
    if b"\x00" in raw[:4096]:
        message = f"Binary file — {len(raw):,} bytes"
        return TabState(
            path=normalized,
            kind="binary",
            language="binary",
            text=message,
            lines=[message],
            line_count=1,
            total_size=len(raw),
        )

    truncated = len(raw) > MAX_PREVIEW_BYTES
    text = raw[:MAX_PREVIEW_BYTES].decode("utf-8", errors="replace")
    lines = text.splitlines() or [""]
    language = language_for_path(target)
    if suffix in MARKDOWN_SUFFIXES:
        return TabState(
            path=normalized,
            kind="markdown",
            language="markdown",
            text=text,
            lines=lines,
            line_count=len(lines),
            total_size=len(raw),
            truncated=truncated,
        )

    language_name = language or "text"
    folds = parse_fold_ranges(text, language_name)
    outline = [
        OutlineItem(label=fold.label, kind=fold.kind, line=fold.start_line)
        for fold in folds
    ]
    tab = TabState(
        path=normalized,
        kind="code",
        language=language_name,
        text=text,
        lines=lines,
        line_count=len(lines),
        total_size=len(raw),
        truncated=truncated,
        fold_ranges=folds,
        outline=outline,
    )
    tab.git = file_line_status(base, normalized, line_count=tab.line_count)
    ensure_highlighted(tab, dark=dark)
    return tab


def _python_fold_kind(node: ast.AST) -> str | None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return "function"
    if isinstance(node, ast.ClassDef):
        return "class"
    if isinstance(node, (ast.For, ast.AsyncFor)):
        return "for"
    if isinstance(node, ast.While):
        return "while"
    if isinstance(node, ast.If):
        return "if"
    if isinstance(node, ast.Try):
        return "try"
    if isinstance(node, (ast.With, ast.AsyncWith)):
        return "with"
    if hasattr(ast, "Match") and isinstance(node, ast.Match):
        return "match"
    return None


class _PythonFoldVisitor(ast.NodeVisitor):
    def __init__(self, lines: list[str], folds: list[FoldRange]) -> None:
        self.lines = lines
        self.folds = folds

    def visit(self, node: ast.AST) -> Any:
        kind = _python_fold_kind(node)
        start = getattr(node, "lineno", None)
        end = getattr(node, "end_lineno", None)
        if kind is not None and isinstance(start, int) and isinstance(end, int) and end > start:
            label = self.lines[start - 1].strip() if 0 < start <= len(self.lines) else ""
            self.folds.append(FoldRange(start_line=start, end_line=end, kind=kind, label=label))
        return super().visit(node)


def parse_python_folds(text: str) -> list[FoldRange]:
    lines = text.splitlines() or [""]
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    folds: list[FoldRange] = []
    _PythonFoldVisitor(lines, folds).visit(tree)
    folds.sort(key=lambda fold: (fold.start_line, fold.end_line))
    return folds


_KEYWORD_KINDS = (
    ("def", "function"),
    ("function", "function"),
    ("class", "class"),
    ("for", "for"),
    ("while", "while"),
    ("if", "if"),
    ("else", "else"),
    ("switch", "switch"),
    ("try", "try"),
    ("catch", "catch"),
    ("func", "function"),
    ("fn", "function"),
    ("impl", "impl"),
    ("struct", "struct"),
    ("enum", "enum"),
    ("interface", "interface"),
)


def _guess_kind(label: str) -> str:
    stripped = label.strip()
    for keyword, kind in _KEYWORD_KINDS:
        if re.search(rf"\b{re.escape(keyword)}\b", stripped):
            return kind
    return "block"


def _strip_comment_and_strings(line: str, state: dict[str, bool]) -> str:
    out: list[str] = []
    index = 0
    quote: str | None = None
    while index < len(line):
        ch = line[index]
        nxt = line[index + 1] if index + 1 < len(line) else ""
        if state.get("block_comment"):
            if ch == "*" and nxt == "/":
                state["block_comment"] = False
                index += 2
                continue
            index += 1
            continue
        if quote is not None:
            if ch == "\\":
                index += 2
                continue
            if ch == quote:
                quote = None
            index += 1
            continue
        if ch == "/" and nxt == "*":
            state["block_comment"] = True
            index += 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            index += 1
            continue
        if (ch == "/" and nxt == "/") or ch == "#":
            break
        out.append(ch)
        index += 1
    return "".join(out)


def parse_brace_folds(text: str) -> list[FoldRange]:
    lines = text.splitlines() or [""]
    stack: list[tuple[int, str]] = []
    folds: list[FoldRange] = []
    state = {"block_comment": False}
    for line_no, line in enumerate(lines, start=1):
        cleaned = _strip_comment_and_strings(line, state)
        for ch in cleaned:
            if ch == "{":
                stack.append((line_no, line.strip()))
            elif ch == "}" and stack:
                open_line, open_label = stack.pop()
                if line_no > open_line:
                    folds.append(
                        FoldRange(
                            start_line=open_line,
                            end_line=line_no,
                            kind=_guess_kind(open_label),
                            label=open_label,
                        )
                    )
    # Deduplicate same start line by keeping the widest range.
    by_start: dict[int, FoldRange] = {}
    for fold in folds:
        existing = by_start.get(fold.start_line)
        if existing is None or fold.end_line > existing.end_line:
            by_start[fold.start_line] = fold
    return sorted(by_start.values(), key=lambda fold: (fold.start_line, fold.end_line))


def parse_fold_ranges(text: str, language: str) -> list[FoldRange]:
    if language == "python":
        return parse_python_folds(text)
    if language in BRACE_LANGUAGES:
        return parse_brace_folds(text)
    return []


def token_style(style: Any, token_type: Any) -> str:
    info = style.style_for_token(token_type)
    parts: list[str] = []
    color = info.get("color")
    if color:
        parts.append(f"#{color}")
    if info.get("bold"):
        parts.append("bold")
    if info.get("italic"):
        parts.append("italic")
    if info.get("underline"):
        parts.append("underline")
    return " ".join(parts)


def highlight_lines(text: str, language: str, *, dark: bool = True) -> list[Text]:
    lines = text.splitlines() or [""]
    result = [Text() for _ in lines]
    try:
        lexer = get_lexer_by_name(language if language != "text" else "text")
    except ClassNotFound:
        lexer = TextLexer()
    style = get_style_by_name("monokai" if dark else "friendly")
    line_index = 0
    for token_type, value in lex(text, lexer):
        style_str = token_style(style, token_type)
        pieces = value.split("\n")
        for piece_index, piece in enumerate(pieces):
            if piece and line_index < len(result):
                result[line_index].append(piece, style=style_str)
            if piece_index < len(pieces) - 1:
                line_index += 1
    return result


def ensure_highlighted(tab: TabState, *, dark: bool) -> None:
    if tab.kind != "code":
        return
    if tab.highlighted is not None and tab.highlight_dark == dark:
        return
    tab.highlighted = highlight_lines(tab.text, tab.language, dark=dark)
    tab.highlight_dark = dark


def visible_line_numbers(tab: TabState) -> list[int]:
    hidden: set[int] = set()
    ranges = {fold.start_line: fold for fold in tab.fold_ranges}
    for start in tab.collapsed:
        fold = ranges.get(start)
        if fold is None:
            continue
        for line_no in range(fold.start_line + 1, fold.end_line + 1):
            hidden.add(line_no)
    limit = min(tab.line_count, MAX_VIEWER_LINES)
    return [line_no for line_no in range(1, limit + 1) if line_no not in hidden]


def fold_start_map(tab: TabState) -> dict[int, FoldRange]:
    by_start: dict[int, FoldRange] = {}
    for fold in tab.fold_ranges:
        existing = by_start.get(fold.start_line)
        if existing is None or fold.end_line > existing.end_line:
            by_start[fold.start_line] = fold
    return by_start


def ensure_line_visible(tab: TabState, line_no: int) -> None:
    for start in list(tab.collapsed):
        for fold in tab.fold_ranges:
            if fold.start_line == start and fold.start_line < line_no <= fold.end_line:
                tab.collapsed.discard(start)


def search_tab_lines(tab: TabState, query: str) -> list[int]:
    needle = query.strip().lower()
    if not needle:
        return []
    return [
        line_no
        for line_no, line in enumerate(tab.lines, start=1)
        if needle in line.lower()
    ]


def tab_display_label(workspace: ViewerWorkspace, index: int, max_width: int = 24) -> str:
    tab = workspace.tabs[index]
    basename = tab.basename
    duplicates = sum(1 for other in workspace.tabs if other.basename == basename)
    label = basename
    if duplicates > 1:
        parent = Path(tab.path).parent.as_posix()
        label = f"{basename} · {parent if parent != '.' else '.'}"
    if len(label) > max_width:
        label = label[: max_width - 1] + "…"
    return label


def collect_project_files(root: Path | str, limit: int = 1000) -> list[str]:
    base = Path(root).resolve()
    from haaarrr.ui.tui.panels import IGNORED_DIRS

    files: list[str] = []
    try:
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(
                name for name in dirnames if name not in IGNORED_DIRS
            )
            for filename in sorted(filenames):
                path = Path(dirpath) / filename
                try:
                    rel = path.relative_to(base).as_posix()
                except ValueError:
                    continue
                files.append(rel)
                if len(files) >= limit:
                    return files
    except OSError:
        return files
    return files


def fuzzy_match(candidate: str, query: str) -> bool:
    needle = query.strip().lower()
    if not needle:
        return True
    haystack = candidate.lower()
    if needle in haystack:
        return True
    iterator = iter(haystack)
    return all(ch in iterator for ch in needle)


def filter_project_files(paths: list[str], query: str, limit: int = 200) -> list[str]:
    needle = query.strip().lower()
    matches = [path for path in paths if fuzzy_match(path, needle)]
    if needle:
        matches.sort(
            key=lambda path: (
                0 if needle in path.lower() else 1,
                len(path),
                path.lower(),
            )
        )
    else:
        matches.sort(key=lambda path: path.lower())
    return matches[:limit]


def external_editor_command(
    path: Path | str, line: int = 1, env: dict[str, str] | None = None
) -> list[str] | None:
    environment = os.environ if env is None else env
    raw = (
        environment.get("HAAARRR_EXTERNAL_EDITOR")
        or environment.get("VISUAL")
        or environment.get("EDITOR")
        or ""
    ).strip()
    abs_path = str(Path(path).resolve())
    if raw:
        try:
            command = shlex.split(raw)
        except ValueError:
            return None
        if not command:
            return None
        program = Path(command[0]).name
        if program in ("code", "code-insiders", "codium", "cursor"):
            return [*command, "-g", f"{abs_path}:{max(1, line)}:1"]
        return [*command, abs_path]
    code = shutil.which("code") or shutil.which("codium") or shutil.which("cursor")
    if code:
        return [code, "-g", f"{abs_path}:{max(1, line)}:1"]
    opener = shutil.which("xdg-open")
    if opener:
        return [opener, abs_path]
    return None


def launch_external(path: Path | str, line: int = 1) -> bool:
    command = external_editor_command(path, line)
    if command is None:
        return False
    try:
        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False
    return True


def build_file_preview(
    root: Path | str, rel: str, *, dark: bool = True
) -> tuple[str, RenderableType]:
    base = Path(root).resolve()
    target = (base / rel).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return "Access denied", Text("Path is outside the project root.")

    if not target.exists():
        return rel, Text(f"File not found: {rel}")
    if target.is_dir():
        return rel, Text(f"{rel} is a directory.")
    try:
        raw = target.read_bytes()
    except OSError as e:
        return rel, Text(f"Could not read {rel}: {e}")

    suffix = target.suffix.lower()
    if b"\x00" in raw[:4096]:
        return f"{rel}  (binary)", Text(f"Binary file — {len(raw):,} bytes")

    truncated = len(raw) > MAX_PREVIEW_BYTES
    text = raw[:MAX_PREVIEW_BYTES].decode("utf-8", errors="replace")
    line_count = text.count("\n") + (0 if text.endswith("\n") else 1)
    language = LANGUAGE_BY_SUFFIX.get(suffix)
    label = language or "text"
    title = f"{rel}  ·  {line_count:,} lines  ·  {label}"
    if truncated:
        title += "  ·  truncated"

    note = (
        Text(
            f"\\n… truncated at {MAX_PREVIEW_BYTES:,} bytes (file is {len(raw):,} bytes)",
            style="dim",
        )
        if truncated
        else None
    )
    if suffix in MARKDOWN_SUFFIXES:
        renderable: RenderableType = RichMarkdown(text)
        if note is not None:
            renderable = Group(renderable, note)
        return title, renderable

    syntax = Syntax(
        text,
        language or "text",
        theme="monokai" if dark else "friendly",
        line_numbers=True,
        word_wrap=False,
        indent_guides=True,
        background_color="default",
    )
    if note is not None:
        return title, Group(syntax, note)
    return title, syntax
