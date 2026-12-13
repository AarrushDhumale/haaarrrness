"""paths.py: keep file tools inside the project.   [YOU: 1.5a]"""

from __future__ import annotations

from pathlib import Path

from haaarrr.tools.tool import ToolError


# TODO(1.5a): Resolve a user/model-supplied path against ctx cwd and refuse to escape it.
# HINT: root = Path(cwd).resolve(); full = (root / p).resolve()
#       (if p is absolute, `root / p` already gives p: pathlib drops the left side.)
# HINT: Inside means full == root, or root in full.parents. Do NOT use a string
#       startswith check: "/proj-evil" starts with "/proj".
# HINT: Outside -> raise ToolError(f"Path is outside the project: {p}")
# GOTCHA: "..foo" is a legal file name. Only the resolved result matters, not a
#         substring check for "..".
# Returns the absolute path as a str.
# TEST: pytest tests/tools/test_basics.py
def resolve_in_cwd(cwd: str, p: str) -> str:
    root = Path(cwd).resolve()
    full = (root / p).resolve()
    if full != root and root not in full.parents:
        raise ToolError(f"Path is outside the project: {p}")
    return str(full)
