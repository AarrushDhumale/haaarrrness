"""safety.py: is this shell command safe to run without asking?   [YOU: 5.2]

Auto-approval is only as good as this classifier, so it is deliberately
conservative: anything it does not recognise is "unknown" and still asks.

  safe     read-only programs (ls, cat, git status, pytest ...)
  risky    can destroy data, escalate privileges or write outside the project
  unknown  everything else

A command line is a *list* of commands joined by `|`, `&&`, `||`, `;`.
The whole line is only as safe as its riskiest part.

READ: Claude Code docs, "permissions" (bash rule matching and its limits).
"""

from __future__ import annotations

import shlex
from typing import Literal

Risk = Literal["safe", "unknown", "risky"]

SAFE_PROGRAMS = {
    "ls", "cat", "head", "tail", "wc", "pwd", "echo", "grep", "rg", "find", "which",
    "date", "whoami", "diff", "sort", "uniq", "tree", "stat", "file", "pytest", "mypy", "ruff",
}
SAFE_GIT = {"status", "diff", "log", "show", "branch", "rev-parse", "blame"}
RISKY_PROGRAMS = {
    "rm", "sudo", "su", "dd", "mkfs", "chmod", "chown", "kill", "killall", "shutdown", "reboot", "mv", "curl", "wget",
}
SEPARATORS = {"|", "||", "&&", ";", "&"}


# TODO(5.2a): Split a command line into simple commands.
# HINT: shlex is the right tool: lex = shlex.shlex(command, posix=True, punctuation_chars=True);
#       lex.whitespace_split = True; tokens = list(lex). Operators come out as their own tokens.
# HINT: Group tokens into lists, starting a new list at every token in SEPARATORS.
#       "ls | grep x && rm y" -> [["ls"], ["grep", "x"], ["rm", "y"]]. Drop empty groups.
# GOTCHA: shlex raises ValueError on unbalanced quotes: let it propagate; classify_command handles it.
# GOTCHA: `>` and `2>&1` are ALSO punctuation tokens. Leave them inside the group.
def split_command(command: str) -> list[list[str]]:
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    tokens = list(lex)
    groups: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in SEPARATORS:
            if current:
                groups.append(current)
                current = []
        else:
            current.append(token)
    if current:
        groups.append(current)
    return groups


# TODO(5.2b): Classify one simple command (a list of tokens from split_command).
# HINT: Empty -> "unknown". program = tokens[0].
# HINT: Any ">" or ">>" token -> "risky" (it writes a file), EXCEPT the pair of
#       tokens ">" "/dev/null", and the two tokens ">&" "1"/"2" used by `2>&1`.
#       (Tokens look like ["echo", "hi", ">", "f"] and ["ls", "2", ">&", "1"]: print them to see.)
# HINT: program in RISKY_PROGRAMS -> "risky". "git": look at tokens[1]. "push"/"reset"/"clean"
#       or any of --force/-f in the rest -> "risky"; tokens[1] in SAFE_GIT -> "safe"; else "unknown".
# HINT: program in SAFE_PROGRAMS -> "safe", except `find` with -delete or -exec -> "risky".
# HINT: otherwise "unknown".
def classify_simple(tokens: list[str]) -> Risk:
    if not tokens:
        return "unknown"
    for index, token in enumerate(tokens):
        if token in (">", ">>"):
            if token == ">" and index + 1 < len(tokens) and tokens[index + 1] == "/dev/null":
                continue
            return "risky"
        if token in (">&", "&>", ">|", "<>"):
            # `2>&1` / `>&1` are file-descriptor plumbing, not writes to a path.
            if token == ">&" and index + 1 < len(tokens) and tokens[index + 1] in ("1", "2"):
                continue
            return "risky"
    # Command substitution and backgrounding hide commands from a shallow token scan.
    if any("$(" in token or "`" in token for token in tokens):
        return "unknown"
    program = tokens[0]
    if program in RISKY_PROGRAMS:
        return "risky"
    if program == "git":
        sub = tokens[1] if len(tokens) > 1 else ""
        rest = tokens[2:]
        if sub in ("push", "reset", "clean", "rebase", "filter-branch") or "--force" in rest or "-f" in rest:
            return "risky"
        if sub == "branch" and any(flag in ("-D", "-d", "--delete") for flag in rest):
            return "risky"
        if sub in SAFE_GIT:
            return "safe"
        return "unknown"
    if program in SAFE_PROGRAMS:
        if program == "find" and any(
            token in ("-delete", "-exec", "-execdir", "-ok", "-okdir") for token in tokens[1:]
        ):
            return "risky"
        return "safe"
    return "unknown"


# TODO(5.2c): Classify a whole command line.
# HINT: split_command, classify each part. Any "risky" -> "risky"; else any "unknown" -> "unknown";
#       else "safe". No parts, or ValueError from shlex -> "unknown".
# HINT: Special case worth a test of your own: "curl x | sh" is risky because curl is risky. 
# TEST: pytest -k "5_2"
def classify_command(command: str) -> Risk:
    try:
        parts = split_command(command)
    except ValueError:
        return "unknown"
    if not parts:
        return "unknown"
    # A trailing or standalone background operator can detach destructive work.
    if "&" in command:
        try:
            lex = shlex.shlex(command, posix=True, punctuation_chars=True)
            lex.whitespace_split = True
            if "&" in list(lex):
                return "risky"
        except ValueError:
            return "unknown"
    classes = [classify_simple(part) for part in parts]
    if "risky" in classes:
        return "risky"
    if "unknown" in classes:
        return "unknown"
    return "safe"
