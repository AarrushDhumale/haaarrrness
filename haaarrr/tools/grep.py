"""grep.py: search file contents with ripgrep.   [YOU: 2.2]

`rg` respects .gitignore and is fast. Install: `sudo apt install ripgrep`.
COMPARE: pi and Claude Code both just shell out to rg.
"""

from __future__ import annotations

from typing import Any

from haaarrr.tools.tool import ToolContext

MAX_GREP_CHARS = 20_000


class GrepTool:
    name = "grep"
    description = (
        "Search file contents with a regular expression (ripgrep). Returns matching lines as "
        "path:line:text. Respects .gitignore."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "Regular expression to search for"},
            "path": {"type": "string", "description": "File or directory to search. Default: the project root."},
            "glob": {"type": "string", "description": 'Only search files matching this glob, e.g. "*.py"'},
            "case_insensitive": {"type": "boolean", "description": "Case-insensitive search"},
        },
        "required": ["pattern"],
    }
    read_only = True

    # TODO(2.2): Implement execute by running `rg`.
    # HINT: args = ["rg", "--line-number", "--no-heading", "--color", "never"], then
    #       "-i" if case_insensitive, then "--glob", glob if given, then "--", pattern, path.
    #       (The "--" stops a pattern starting with "-" being read as a flag.)
    #       path defaults to "." and goes through resolve_in_cwd.
    # HINT: Run with asyncio.create_subprocess_exec(*args, cwd=ctx.cwd, stdout=PIPE, stderr=PIPE).
    #       Never build a shell string from model input: that's command injection.
    # HINT: rg exit codes: 0 = matches, 1 = no matches (NOT an error: return "No matches found."),
    #       2 = real error -> raise ToolError with its stderr.
    # HINT: Strip the leading "./" from each line; truncate with truncate_middle(text, MAX_GREP_CHARS).
    # GOTCHA: If rg isn't installed, create_subprocess_exec raises FileNotFoundError: turn it
    #         into a ToolError telling the user to install ripgrep.
    # TEST: pytest tests/tools/test_shell.py -k grep
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        raise NotImplementedError("TODO(2.2): grep")


grep_tool = GrepTool()
