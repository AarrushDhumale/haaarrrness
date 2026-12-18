"""permissions.py: decide which tool calls run without asking.      [YOU: 2.4]

Every harness has this: Claude Code's allow/ask/deny rules, opencode's
`permission` config, Codex's approval modes. The model proposes, the
human (or a policy) disposes.

Our model:
  rule = { tool: "bash" | "*", pattern?: "git *", decision: "allow" | "ask" | "deny" }
  The "subject" of a call is what the pattern matches against:
    bash -> the command; file tools -> the path; grep -> the pattern.

COMPARE: opencode docs "Permissions"; Claude Code docs "settings -> permissions".
"""

from __future__ import annotations

import os
import re
from collections.abc import Awaitable, Callable
from typing import Literal, NotRequired, TypedDict

from haaarrr.safety import classify_command
from haaarrr.tools.tool import ToolContext
from haaarrr.types import ToolUseBlock

Decision = Literal["allow", "ask", "deny"]


class PermissionRule(TypedDict):
    # Tool name, or "*" for any tool.
    tool: str
    # Glob-ish pattern on the call's subject; `*` matches anything. Omit = match all.
    pattern: NotRequired[str]
    decision: Decision


# What the UI answers when asked.
PromptAnswer = Literal["once", "always", "deny"]

READ_ONLY_TOOLS = {"read_file", "list_files", "grep"}


# TODO(2.4a): What should a rule pattern be matched against?
# HINT: bash -> input["command"]; read_file/write_file/edit_file/list_files -> input["path"];
#       grep -> input["pattern"]; anything else -> "". Coerce to str; missing -> "".
SUBJECT_FIELDS: dict[str, str] = {
    "bash": "command",
    "read_file": "path",
    "write_file": "path",
    "edit_file": "path",
    "list_files": "path",
    "grep": "pattern",
}


def subject_of(call: ToolUseBlock) -> str:
    field = SUBJECT_FIELDS.get(call["name"])
    if field is None:
        return ""
    return str(call["input"].get(field) or "")


# TODO(2.4b): Glob match where `*` matches any run of characters (including none)
#             and everything else is literal. The WHOLE subject must match.
# HINT: re.escape each literal piece (pattern.split("*")), join the pieces with ".*",
#       and use re.fullmatch with re.DOTALL so `*` also crosses newlines.
#       (fnmatch is tempting but it also treats ? and [] as special. Not what we want.)
# GOTCHA: "git *" should match "git status" but NOT "git": and that's fine.
def match_pattern(pattern: str, subject: str) -> bool:
    pieces = [re.escape(piece) for piece in pattern.split("*")]
    return re.fullmatch(".*".join(pieces), subject, re.DOTALL) is not None


# TODO(2.4c): Evaluate the rules for a call.
# HINT: Collect the rules that match (rule["tool"] is call["name"] or "*", AND the
#       pattern is absent or match_pattern matches subject_of(call)).
# HINT: Precedence: any matching "deny" wins; else any "allow"; else any "ask".
#       (Deny-wins is the safe choice: an allow rule can never punch a hole in a deny.)
# HINT: No matching rule -> default: READ_ONLY_TOOLS are "allow", everything else "ask".
# TEST: pytest tests/test_permissions.py
def evaluate(rules: list[PermissionRule], call: ToolUseBlock) -> Decision:
    subject = subject_of(call)
    matches: list[Decision] = []
    for rule in rules:
        if rule["tool"] not in (call["name"], "*"):
            continue
        pattern = rule.get("pattern")
        if pattern is not None and not match_pattern(pattern, subject):
            continue
        matches.append(rule["decision"])

    if "deny" in matches:
        return "deny"
    if "allow" in matches:
        return "allow"
    if "ask" in matches:
        return "ask"
    return "allow" if call["name"] in READ_ONLY_TOOLS else "ask"


class PermissionChecker:
    """The gate the loop calls. (Implements loop.PermissionGate.)"""

    def __init__(
        self,
        rules: list[PermissionRule] | None = None,
        prompt: Callable[[ToolUseBlock], Awaitable[PromptAnswer]] | None = None,
    ) -> None:
        self.rules: list[PermissionRule] = rules if rules is not None else []
        self.prompt = prompt

    # TODO(2.4d): Decide.
    # HINT: evaluate -> "allow" -> True, "deny" -> False,
    #       "ask" -> answer = await self.prompt(call):
    #          "once"   -> True
    #          "always" -> append {"tool": call["name"], "pattern": subject_of(call), "decision": "allow"}
    #                      to self.rules, then True
    #          "deny"   -> False
    # HINT: With no prompt function (headless mode), "ask" -> False. Safer default.
    async def check(self, call: ToolUseBlock) -> bool:
        decision = evaluate(self.rules, call)
        if decision == "allow":
            return True
        if decision == "deny" or self.prompt is None:
            return False

        answer = await self.prompt(call)
        if answer == "always":
            self.rules.append({"tool": call["name"], "pattern": subject_of(call), "decision": "allow"})
            return True
        return answer == "once"


class AllowAll:
    """A gate that allows everything: for `--yolo` mode and tests. [GIVEN]"""

    async def check(self, call: ToolUseBlock) -> bool:
        return True


allow_all = AllowAll()


# ---------------------------------------------------------------------------
# Stage 5.3: permission LEVELS. A level is a policy that sits on top of the rules.
#
#   manual     ask for everything that is not read-only (the default)
#   auto-safe  also auto-approve edits inside the project and shell commands
#              that safety.classify_command calls "safe"; ask for the rest
#   yolo       approve everything (same as --yolo)
# ---------------------------------------------------------------------------
PermissionLevel = Literal["manual", "auto-safe", "yolo"]
LEVELS: tuple[PermissionLevel, ...] = ("manual", "auto-safe", "yolo")


# TODO(5.3a): What does a level say about one call?  Returns "allow" or "ask" (never "deny").
# HINT: "yolo" -> "allow". Any level: call["name"] in READ_ONLY_TOOLS -> "allow".
# HINT: "manual" -> "ask" for everything else.
# HINT: "auto-safe":
#         bash        -> "allow" only if classify_command(subject_of(call)) == "safe"
#         edit_file   -> "allow" if the path is inside ctx.cwd AND the file was already read
#         write_file  -> "allow" if the path is inside ctx.cwd AND (the file does not exist
#                        yet OR it was already read)
#         anything else -> "ask"
# HINT: Resolve the path like the tools do: full = os.path.normpath(os.path.join(ctx.cwd, path)).
#       "Inside" means full == cwd or full starts with cwd + os.sep. ctx.read_files holds ABSOLUTE paths.
# GOTCHA: "../outside.txt" normalises to a path outside the project: "ask".
def level_decision(level: PermissionLevel, call: ToolUseBlock, ctx: ToolContext) -> Decision:
    if level == "yolo":
        return "allow"
    name = call["name"]
    if name in READ_ONLY_TOOLS:
        return "allow"
    if level == "manual":
        return "ask"
    if name == "bash":
        return "allow" if classify_command(subject_of(call)) == "safe" else "ask"
    if name in ("edit_file", "write_file"):
        path = call["input"].get("path")
        if not path:
            return "ask"
        cwd = os.path.normpath(ctx.cwd)
        full = os.path.normpath(os.path.join(cwd, str(path)))
        inside = full == cwd or full.startswith(cwd + os.sep)
        if not inside:
            return "ask"
        if name == "edit_file":
            return "allow" if full in ctx.read_files else "ask"
        if os.path.exists(full) and full not in ctx.read_files:
            return "ask"
        return "allow"
    return "ask"


class LeveledChecker:
    """The gate for stage 5: rules first, then the level, then the user. (Implements loop.PermissionGate.)"""

    def __init__(
        self,
        level: PermissionLevel,
        ctx: ToolContext,
        rules: list[PermissionRule] | None = None,
        prompt: Callable[[ToolUseBlock], Awaitable[PromptAnswer]] | None = None,
    ) -> None:
        self.level: PermissionLevel = level
        self.ctx = ctx
        self.rules: list[PermissionRule] = rules if rules is not None else []
        self.prompt = prompt

    # TODO(5.3b): Decide.
    # HINT: 1. evaluate(self.rules, call) == "deny" -> False. A deny rule beats every level, even yolo.
    #       2. level_decision(...) == "allow" or evaluate(...) == "allow" -> True.
    #       3. Otherwise ask like PermissionChecker.check does (2.4d): no prompt -> False;
    #          "once" -> True; "always" -> append an allow rule for this subject, True; "deny" -> False.
    async def check(self, call: ToolUseBlock) -> bool:
        decision = evaluate(self.rules, call)
        if decision == "deny":
            return False
        if level_decision(self.level, call, self.ctx) == "allow" or decision == "allow":
            return True
        if self.prompt is None:
            return False
        answer = await self.prompt(call)
        if answer == "always":
            self.rules.append({"tool": call["name"], "pattern": subject_of(call), "decision": "allow"})
            return True
        return answer == "once"
