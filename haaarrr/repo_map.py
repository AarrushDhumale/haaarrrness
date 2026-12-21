"""repo_map.py: fast, dependency-free symbol map and symbol search.

A full LSP is heavy; a lightweight symbol index already gives the model the
shape of a codebase: files, classes, functions, methods, types and constants
with line numbers. Python uses the built-in `ast`; other common languages use
conservative line regexes. Exposed to the agent as two read-only tools:
`repo_map` and `search_symbols`.
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolContext, ToolError
from haaarrr.tools.truncate import truncate_middle

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    ".next",
    ".tox",
    "coverage",
    ".haaarrr",
}
CODE_EXTENSIONS = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".kts",
    ".scala",
    ".cs",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".cxx",
    ".hpp",
    ".rb",
    ".php",
    ".sh",
    ".swift",
    ".sql",
}
MAX_FILE_BYTES = 1_500_000


@dataclass
class Symbol:
    name: str
    kind: str
    path: str
    line: int
    detail: str = ""


@dataclass
class RepoMap:
    root: str
    symbols: list[Symbol] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    def render(self, max_symbols_per_file: int = 40, max_chars: int = 20_000) -> str:
        if not self.symbols and not self.files:
            return "No symbols found."
        by_file: dict[str, list[Symbol]] = {}
        for symbol in self.symbols:
            by_file.setdefault(symbol.path, []).append(symbol)
        lines: list[str] = []
        source_files = sorted(by_file) if by_file else sorted(self.files)
        for rel in source_files:
            lines.append(rel)
            symbols = by_file.get(rel, [])
            for symbol in symbols[:max_symbols_per_file]:
                detail = f" — {symbol.detail}" if symbol.detail else ""
                lines.append(f"  {symbol.line}: [{symbol.kind}] {symbol.name}{detail}")
            if len(symbols) > max_symbols_per_file:
                lines.append(f"  ... ({len(symbols) - max_symbols_per_file} more symbols)")
        if not lines:
            return "No symbols found."
        return truncate_middle("\n".join(lines), max_chars)

    def search(self, query: str, kind: str | None = None) -> list[Symbol]:
        needle = query.strip().lower()
        matches: list[Symbol] = []
        for symbol in self.symbols:
            if kind and symbol.kind != kind:
                continue
            haystack = f"{symbol.name} {symbol.detail}".lower()
            if not needle or needle in haystack:
                matches.append(symbol)
        matches.sort(key=lambda s: (s.path, s.line, s.name))
        return matches


class _PythonVisitor(ast.NodeVisitor):
    def __init__(self, path: str, symbols: list[Symbol]) -> None:
        self.path = path
        self.symbols = symbols
        self.class_stack: list[str] = []

    def _add(self, name: str, kind: str, node: ast.AST, detail: str = "") -> None:
        self.symbols.append(Symbol(name=name, kind=kind, path=self.path, line=getattr(node, "lineno", 1), detail=detail))

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add(node.name, "class", node)
        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if self.class_stack:
            name = f"{self.class_stack[-1]}.{node.name}"
            self._add(name, "method", node, detail=f"{len(node.args.args)} args")
        else:
            self._add(node.name, "function", node, detail=f"{len(node.args.args)} args")
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id.isupper():
                self._add(target.id, "constant", node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name) and node.target.id.isupper():
            self._add(node.target.id, "constant", node)
        self.generic_visit(node)


def _extract_python(text: str, path: str) -> list[Symbol]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    symbols: list[Symbol] = []
    _PythonVisitor(path, symbols).visit(tree)
    return symbols


_JS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\("), "function"),
    (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)"), "class"),
    (re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)"), "interface"),
    (re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*="), "type"),
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
        ),
        "function",
    ),
]
_GO_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(\w+)\s*\("), "function"),
    (re.compile(r"^\s*type\s+(\w+)\s+struct\b"), "struct"),
    (re.compile(r"^\s*type\s+(\w+)\s+interface\b"), "interface"),
    (re.compile(r"^\s*type\s+(\w+)\s+"), "type"),
]
_RUST_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)"), "function"),
    (re.compile(r"^\s*(?:pub\s+)?struct\s+(\w+)"), "struct"),
    (re.compile(r"^\s*(?:pub\s+)?enum\s+(\w+)"), "enum"),
    (re.compile(r"^\s*(?:pub\s+)?trait\s+(\w+)"), "trait"),
    (re.compile(r"^\s*(?:pub\s+)?(?:type|const|static)\s+(\w+)"), "type"),
]
_RUBY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*def\s+(?:self\.)?([A-Za-z_]\w*[!?=]?)"), "method"),
    (re.compile(r"^\s*class\s+([A-Za-z_]\w*)"), "class"),
    (re.compile(r"^\s*module\s+([A-Za-z_]\w*)"), "module"),
]
_SHELL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\)\s*\{"), "function"),
]
_CSHARP_JAVA_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*(?:public|private|protected|internal|abstract|final|sealed|static|\s)*"
                r"(?:class|interface|enum|record|struct)\s+(\w+)"), "class"),
]
_C_FAMILY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*(?:typedef\s+)?(?:struct|class|enum|union)\s+(\w+)"), "struct"),
    (
        re.compile(
            r"^\s*(?:static\s+|inline\s+|extern\s+|const\s+|virtual\s+|async\s+|public\s+|private\s+|protected\s+)*"
            r"[A-Za-z_][\w:<>,\s*&]*\s+([A-Za-z_~]\w*)\s*\([^;]*\)\s*(?:const\s*)?\{"
        ),
        "function",
    ),
]


def _extract_regex(text: str, path: str) -> list[Symbol]:
    ext = Path(path).suffix.lower()
    if ext in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}:
        patterns = _JS_PATTERNS
    elif ext == ".go":
        patterns = _GO_PATTERNS
    elif ext == ".rs":
        patterns = _RUST_PATTERNS
    elif ext == ".rb":
        patterns = _RUBY_PATTERNS
    elif ext in {".sh", ".bash"}:
        patterns = _SHELL_PATTERNS
    elif ext in {".java", ".kt", ".kts", ".scala", ".cs", ".swift"}:
        patterns = _CSHARP_JAVA_PATTERNS
    else:
        patterns = _C_FAMILY_PATTERNS
    symbols: list[Symbol] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "#", "/*", "*")):
            continue
        for pattern, kind in patterns:
            match = pattern.search(line)
            if match:
                name = match.group(1)
                symbols.append(Symbol(name=name, kind=kind, path=path, line=lineno))
                break
    return symbols


def build_repo_map(root: str, max_files: int = 2000) -> RepoMap:
    root_path = Path(root).resolve()
    result = RepoMap(root=str(root_path))
    file_count = 0
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".haaarrr"))
        for filename in sorted(filenames):
            if file_count >= max_files:
                return result
            full = Path(dirpath) / filename
            if full.suffix.lower() not in CODE_EXTENSIONS:
                continue
            if full.is_symlink() and root_path not in full.resolve().parents:
                continue
            try:
                if full.stat().st_size > MAX_FILE_BYTES:
                    continue
                rel = full.relative_to(root_path).as_posix()
                text = full.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            file_count += 1
            result.files.append(rel)
            if full.suffix.lower() in {".py", ".pyi"}:
                result.symbols.extend(_extract_python(text, rel))
            else:
                result.symbols.extend(_extract_regex(text, rel))
    return result


class RepoMapTool:
    name = "repo_map"
    description = (
        "Build a compact symbol map of the codebase: files plus classes, functions, methods and types "
        "with line numbers. Use this before grepping in an unfamiliar project."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Directory to map, relative to the project root. Default '.'."},
            "max_chars": {"type": "integer", "description": "Maximum output characters. Default 20000."},
        },
    }
    read_only = True

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        base = resolve_in_cwd(ctx.cwd, str(input.get("path") or "."))
        if not Path(base).is_dir():
            raise ToolError(f"Not a directory: {input.get('path') or '.'}")
        repo_map = build_repo_map(base)
        max_chars = int(input.get("max_chars") or 20_000)
        return repo_map.render(max_chars=max_chars)


class SymbolSearchTool:
    name = "search_symbols"
    description = (
        "Search code symbols (functions, classes, methods, types) by name across the project. "
        "Returns path:line: [kind] name."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Symbol name substring to search for"},
            "kind": {
                "type": "string",
                "description": "Optional symbol kind filter: function, method, class, interface, struct, type, constant, enum, trait, module",
            },
            "path": {"type": "string", "description": "Directory to search, relative to project root. Default '.'."},
        },
        "required": ["query"],
    }
    read_only = True

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        query = str(input.get("query") or "")
        kind_value = input.get("kind")
        kind = str(kind_value) if kind_value else None
        base = resolve_in_cwd(ctx.cwd, str(input.get("path") or "."))
        if not Path(base).is_dir():
            raise ToolError(f"Not a directory: {input.get('path') or '.'}")
        matches = build_repo_map(base).search(query, kind)
        if not matches:
            return "No matching symbols found."
        limit = 200
        shown = matches[:limit]
        lines = [f"{s.path}:{s.line}: [{s.kind}] {s.name}" for s in shown]
        if len(matches) > limit:
            lines.append(f"... ({len(matches) - limit} more symbols not shown)")
        return "\n".join(lines)


repo_map_tool = RepoMapTool()
symbol_search_tool = SymbolSearchTool()
