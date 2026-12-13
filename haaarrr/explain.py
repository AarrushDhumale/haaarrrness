"""explain.py: say what the agent is doing in plain English.   [YOU: 6.1, 6.2]

Beginners watching an agent run `find . -name '*.py' -exec grep -l foo {} +`
learn nothing. This module turns tool calls and shell commands into
sentences, and results into one-line outcomes, so the CLI can show:

    > Reading lines 1-50 of src/app.py
      ok: read 50 lines

The model's own commentary is not enough: it can be wrong or silent. These
explanations come from the harness, from the actual call that will run.
"""

from __future__ import annotations

from dataclasses import dataclass

from haaarrr.safety import Risk
from haaarrr.types import ToolResultBlock, ToolUseBlock

# What common programs do. Extend it as you meet new ones: this table IS the "beginner mode".
PROGRAM_GLOSSARY: dict[str, str] = {
    "ls": "lists files in a folder",
    "cat": "prints a file's contents",
    "grep": "searches text for a pattern",
    "rg": "searches files for a pattern (fast grep)",
    "find": "searches for files by name or property",
    "git": "version control",
    "pytest": "runs the project's tests",
    "python": "runs a Python program",
    "pip": "installs Python packages",
    "rm": "DELETES files",
    "sudo": "runs a command with administrator rights",
    "curl": "downloads from or talks to a web address",
    "echo": "prints text",
    "head": "shows the first lines of a file",
    "tail": "shows the last lines of a file",
    "wc": "counts lines, words or bytes",
    "mv": "moves or renames files",
    "mkdir": "creates a folder",
}

# Flags worth explaining: (program, flag) -> meaning.
FLAG_GLOSSARY: dict[tuple[str, str], str] = {
    ("ls", "-l"): "long format (sizes, dates)",
    ("ls", "-a"): "include hidden files",
    ("grep", "-r"): "search folders recursively",
    ("grep", "-i"): "ignore upper/lower case",
    ("grep", "-n"): "show line numbers",
    ("rm", "-r"): "delete folders and everything inside",
    ("rm", "-f"): "never ask, ignore missing files",
    ("pytest", "-q"): "quiet output",
    ("pytest", "-x"): "stop at the first failure",
    ("git", "--force"): "overwrite remote history",
}


@dataclass
class CommandPart:
    program: str
    args: list[str]
    meaning: str
    flags: list[str]  # "-l: long format (sizes, dates)" style lines, only for known flags
    risk: Risk


# TODO(6.1a): One sentence describing a tool call.
# HINT: Exact formats the tests check:
#   read_file   "Reading {path}"; with offset and/or limit: "Reading lines {a}-{b} of {path}"
#               where a = offset or 1 and b = a + limit - 1 (no limit: "Reading {path} from line {a}")
#   list_files  "Listing files matching {pattern} in {path}" (defaults: pattern "**/*", path ".")
#   grep        "Searching for '{pattern}'", plus " in {path}" when a path is given
#   write_file  "Writing {n} characters to {path}"   (n = len of content)
#   edit_file   "Editing {path}: replacing one block of text"; with replace_all: "...replacing every match"
#   bash        "Running shell command: {first line of the command}"
#   anything else "Calling {name}"
# HINT: input.get(...) everywhere. A malformed call must still produce a sentence, never raise.
def describe_tool_call(call: ToolUseBlock) -> str:
    raise NotImplementedError("TODO(6.1a): describe_tool_call")


# TODO(6.1b): Break a shell command into explained parts.
# HINT: Reuse haaarrr.safety.split_command (5.2a) to get the simple commands and classify_simple (5.2b)
#       for each part's risk. Don't write a second parser.
# HINT: program = tokens[0]; args = tokens[1:]; meaning = PROGRAM_GLOSSARY.get(program, "unknown program").
#       flags = [f"{a}: {FLAG_GLOSSARY[(program, a)]}" for each arg found in FLAG_GLOSSARY].
# HINT: shlex errors (ValueError) -> return [] and let the caller say "could not parse".
# TEST: pytest -k "6_1b"
def explain_command(command: str) -> list[CommandPart]:
    raise NotImplementedError("TODO(6.1b): explain_command")


# TODO(6.2): One-line outcome of a tool result. result["content"] is what the model saw.
# HINT: result.get("is_error") -> "Failed: " + first line of content.
# HINT: By call["name"]:
#   read_file   "Read {n} lines" (count lines of content that start with a line-number column; simplest:
#               count non-empty lines, minus 1 if the last line starts with "... (")
#               content "(empty file)" -> "File is empty"
#   list_files  "No files found." stays as is; else "Found {n} files" (count lines, minus a trailing "... (" line)
#   grep        "No matches found." stays; else "{n} matching lines"
#   bash        "[timed out" in content -> "Command timed out"; "[exit code N]" at the end -> "Command failed (exit code N)";
#               else "Command finished"
#   write_file / edit_file   the first line of content
#   other       "Done"
def summarize_result(call: ToolUseBlock, result: ToolResultBlock) -> str:
    raise NotImplementedError("TODO(6.2): summarize_result")
