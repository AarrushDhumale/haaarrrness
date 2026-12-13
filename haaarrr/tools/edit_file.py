"""edit_file.py: exact string replacement.   [YOU: 2.1b]

Why not "apply this diff" or "replace lines 10-20"? Line numbers go stale and
diffs are hard for models to emit exactly. An exact old_string -> new_string
replacement that must match UNIQUELY is robust: it fails loudly when the model
is wrong, and the error tells it how to fix the call.

COMPARE: opencode's edit tool tries several fuzzy-matching strategies;
         pi's edit is the simple exact version.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolContext, ToolError


class EditFileTool:
    name = "edit_file"
    description = (
        "Edit a file by replacing an exact string with another. old_string must match the file "
        "EXACTLY (including whitespace) and be unique, unless replace_all is true. "
        "You must read_file the file first."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "File path, relative to the project root"},
            "old_string": {"type": "string", "description": "The exact text to replace"},
            "new_string": {"type": "string", "description": "The replacement text"},
            "replace_all": {"type": "boolean", "description": "Replace every occurrence. Default false."},
        },
        "required": ["path", "old_string", "new_string"],
    }
    read_only = False

    # TODO(2.1b): Implement execute. Raise ToolError, in this order, for:
    #   1. file doesn't exist            -> f"File not found: {path}"
    #   2. not in ctx.read_files         -> a message telling the model to read the file first
    #   3. old_string == new_string      -> "old_string and new_string are identical: no change"
    #   4. old_string is empty           -> a clear error
    #   5. old_string not in the content -> "old_string not found in {path}" (+ hint: check whitespace)
    #   6. found N>1 times and not replace_all
    #                                    -> f"old_string found {N} times in {path}; add more surrounding context to make it unique, or set replace_all"
    # HINT: content.count(old) counts non-overlapping occurrences.
    # HINT: Replace LITERALLY: content.replace(old, new, count) (count=-1 for all, 1 otherwise).
    #       Don't use regex, and don't treat backslashes specially.
    # HINT: Return f"Edited {rel} ({n} replacement{'s' if n != 1 else ''})".
    # TEST: pytest tests/tools/test_files.py -k edit
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        path_text = str(input["path"])
        full = resolve_in_cwd(ctx.cwd, path_text)
        path = Path(full)
        if not path.is_file():
            raise ToolError(f"File not found: {path_text}")
        if full not in ctx.read_files:
            raise ToolError(f"Read the file first with read_file before editing: {path_text}")

        old = str(input["old_string"])
        new = str(input["new_string"])
        if old == new:
            raise ToolError("old_string and new_string are identical: no change")
        if not old:
            raise ToolError("old_string must not be empty")

        content = path.read_text(encoding="utf-8")
        found = content.count(old)
        if found == 0:
            raise ToolError(f"old_string not found in {path_text}. Check whitespace and exact text.")
        replace_all = bool(input.get("replace_all"))
        if found > 1 and not replace_all:
            raise ToolError(
                f"old_string found {found} times in {path_text}; "
                "add more surrounding context to make it unique, or set replace_all"
            )

        updated = content.replace(old, new, -1 if replace_all else 1)
        path.write_text(updated, encoding="utf-8")
        rel = os.path.relpath(full, ctx.cwd)
        count = found if replace_all else 1
        return f"Edited {rel} ({count} replacement{'s' if count != 1 else ''})"


edit_file_tool = EditFileTool()
