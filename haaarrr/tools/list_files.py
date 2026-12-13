"""list_files.py: find files by glob pattern.   [YOU: 1.5c]"""

from __future__ import annotations

from typing import Any

from haaarrr.tools.tool import ToolContext

LIST_LIMIT = 500
IGNORED_DIRS = ["node_modules", ".git", "dist", "build", ".next", ".venv", "__pycache__"]


class ListFilesTool:
    name = "list_files"
    description = (
        "List files in the project matching a glob pattern (default: all files). "
        "Ignores node_modules, .git, build output and virtualenvs. Paths are relative to the project root."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": 'Glob pattern, e.g. "**/*.py" or "src/*.ts". Default "**/*".'},
            "path": {"type": "string", "description": "Directory to search in, relative to the project root. Default: the root."},
        },
    }
    read_only = True

    # TODO(1.5c): Implement execute.
    # HINT: base = resolve_in_cwd(ctx.cwd, input.get("path") or ".")
    # HINT: Path(base).glob(pattern) handles "**/*.py". Keep only files (is_file()).
    # HINT: Skip anything with a path part in IGNORED_DIRS: check path.relative_to(base).parts.
    # HINT: Return paths relative to ctx.cwd (NOT base), sorted, one per line.
    #       Use forward slashes (Path.as_posix()).
    # HINT: Nothing found -> "No files found."
    # HINT: Cap at LIST_LIMIT; if more, append f"... ({n} more files not shown)".
    # GOTCHA: Path.glob("**/*") walks into ignored dirs before you filter. Fine for now;
    #         for big repos, walk with os.walk and prune dirs in place instead.
    # TEST: pytest tests/tools/test_files.py -k list
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        raise NotImplementedError("TODO(1.5c): list_files")


list_files_tool = ListFilesTool()
