"""write_file.py: create or overwrite a file.   [YOU: 2.1a]"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolContext, ToolError


class WriteFileTool:
    name = "write_file"
    description = (
        "Create a new file or completely overwrite an existing one. "
        "To change part of an existing file, prefer edit_file. "
        "You must read_file an existing file before overwriting it."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path, relative to the project root"},
            "content": {"type": "string", "description": "The full new contents of the file"},
        },
        "required": ["path", "content"],
    }
    read_only = False

    # TODO(2.1a): Implement execute.
    # HINT: full = resolve_in_cwd(...). If the file EXISTS and full is not in
    #       ctx.read_files -> raise ToolError with a message that says to read the file first.
    #       (Stops the model clobbering a file it never looked at.)
    # HINT: Create parent dirs: Path(full).parent.mkdir(parents=True, exist_ok=True)
    # HINT: Write UTF-8. Then add full to ctx.read_files (the model now knows the content).
    # HINT: Return f"Wrote {nbytes} bytes to {rel}" where nbytes = len(content.encode("utf-8"))
    #       and rel is the path relative to ctx.cwd (use os.path.relpath).
    # TEST: pytest tests/tools/test_files.py -k write
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        full = resolve_in_cwd(ctx.cwd, str(input["path"]))
        path = Path(full)
        rel = os.path.relpath(full, ctx.cwd)

        if path.exists() and full not in ctx.read_files:
            raise ToolError(f"Read the file first with read_file before overwriting: {rel}")

        content = str(input["content"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        ctx.read_files.add(full)
        return f"Wrote {len(content.encode('utf-8'))} bytes to {rel}"


write_file_tool = WriteFileTool()
