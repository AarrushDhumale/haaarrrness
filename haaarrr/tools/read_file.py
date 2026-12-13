"""read_file.py: read a text file with line numbers.   [YOU: 1.5b]"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolContext, ToolError

DEFAULT_READ_LIMIT = 2000


class ReadFileTool:
    name = "read_file"
    description = (
        "Read a text file from the project. Returns lines prefixed with line numbers. "
        "Use offset (1-based line) and limit to read a slice of a large file."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path, relative to the project root"},
            "offset": {"type": "integer", "description": "First line to read (1-based). Default 1."},
            "limit": {"type": "integer", "description": f"Max lines to read. Default {DEFAULT_READ_LIMIT}."},
        },
        "required": ["path"],
    }
    read_only = True

    # TODO(1.5b): Implement execute.
    # HINT: Resolve with resolve_in_cwd (1.5a). Missing file -> raise ToolError(f"File not found: {path}")
    #       (catch FileNotFoundError).
    # HINT: A directory -> IsADirectoryError: turn it into a ToolError too.
    # HINT: Read as UTF-8 text, splitlines(). Slice [offset-1 : offset-1+limit].
    # HINT: Format each line as the 1-based line number right-aligned in 6 chars,
    #       then a TAB, then the text:  f"{n:>6}\t{line}". Line numbers let the model
    #       refer to places precisely, and they're how it knows where `offset` landed.
    # HINT: Empty file -> "(empty file)".
    # HINT: If lines remain after the slice, append a footer line:
    #       f"... ({remaining} more lines; use offset={next} to continue)"
    # HINT: Record the ABSOLUTE path in ctx.read_files (the write guard in 2.1 uses it).
    # TEST: pytest tests/tools/test_files.py -k read
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        path = input["path"]
        full = resolve_in_cwd(ctx.cwd, path)
        try:
            data = Path(full).read_text(encoding="utf-8")
        except FileNotFoundError:
            raise ToolError(f"File not found: {path}") from None
        except IsADirectoryError:
            raise ToolError(f"Is a directory: {path}") from None
        except OSError as e:
            raise ToolError(str(e)) from None

        ctx.read_files.add(full)
        lines = data.splitlines()
        if not lines:
            return "(empty file)"

        offset = int(input.get("offset") or 1)
        limit = int(input.get("limit") or DEFAULT_READ_LIMIT)
        start = max(offset - 1, 0)
        selected = lines[start : start + limit]
        out = "\n".join(f"{start + i + 1:>6}\t{line}" for i, line in enumerate(selected))

        remaining = len(lines) - (start + len(selected))
        if remaining > 0:
            out += f"\n... ({remaining} more lines; use offset={start + len(selected) + 1} to continue)"
        return out


read_file_tool = ReadFileTool()
