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

import hashlib
import json
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

from haaarrr.hooks import HookManager
from haaarrr.jsonc import strip_json_comments as _strip_json_comments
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

READ_ONLY_TOOLS = {"read_file", "list_files", "grep", "repo_map", "search_symbols"}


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
def _rule_matches(rule: PermissionRule, call: ToolUseBlock, subject: str) -> bool:
    if rule["tool"] not in (call["name"], "*"):
        return False
    pattern = rule.get("pattern")
    return pattern is None or match_pattern(pattern, subject)


def evaluate(
    rules: list[PermissionRule],
    call: ToolUseBlock,
    policies: list[PermissionRule] | None = None,
) -> Decision:
    subject = subject_of(call)
    for policy in policies or []:
        if policy.get("decision") == "deny" and _rule_matches(policy, call, subject):
            return "deny"
    matches: list[Decision] = []
    for rule in rules:
        if not _rule_matches(rule, call, subject):
            continue
        matches.append(rule["decision"])

    if "deny" in matches:
        return "deny"
    if "allow" in matches:
        return "allow"
    if "ask" in matches:
        return "ask"
    return "allow" if call["name"] in READ_ONLY_TOOLS else "ask"


def _validate_rules(raw: Any, label: str) -> list[PermissionRule]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{label} must be a list")
    rules: list[PermissionRule] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"{label} entries must be objects")
        tool = item.get("tool")
        decision = item.get("decision")
        pattern = item.get("pattern")
        if not isinstance(tool, str) or not tool:
            raise ValueError(f"{label}: rule needs a non-empty 'tool'")
        if decision not in ("allow", "ask", "deny"):
            raise ValueError(f"{label}: invalid decision {decision!r}")
        if pattern is not None and not isinstance(pattern, str):
            raise ValueError(f"{label}: 'pattern' must be a string")
        rule: PermissionRule = {"tool": tool, "decision": decision}
        if pattern is not None:
            rule["pattern"] = pattern
        rules.append(rule)
    return rules


def load_permission_config(path: str | Path) -> tuple[list[PermissionRule], list[PermissionRule]]:
    """Load {'rules': [...], 'policies': [...]} from a JSON/JSONC file. Missing file -> empty lists."""
    p = Path(path)
    if not p.is_file():
        return [], []
    data = json.loads(_strip_json_comments(p.read_text(encoding="utf-8")))
    if not isinstance(data, dict):
        raise ValueError("permission config must be a JSON object")
    return _validate_rules(data.get("rules"), "rules"), _validate_rules(data.get("policies"), "policies")


def load_project_permissions(path: str | Path) -> tuple[list[PermissionRule], list[PermissionRule], int]:
    """Load a permission file that came with a project: it may restrict, never allow.

    Returns (rules, policies, number of ignored allow rules).
    """
    rules, policies = load_permission_config(path)
    kept_rules = [r for r in rules if r["decision"] != "allow"]
    kept_policies = [r for r in policies if r["decision"] != "allow"]
    ignored = len(rules) + len(policies) - len(kept_rules) - len(kept_policies)
    return kept_rules, kept_policies, ignored


def default_approvals_path(cwd: str | Path) -> Path:
    """Where the 'always' answers for a project live: in the user's home, not in the project."""
    root = Path(cwd).resolve()
    digest = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
    return Path.home() / ".haaarrr" / "approvals" / f"{root.name}-{digest}.json"


class ApprovalStore:
    """Durable project-scoped saved approvals (the 'always' answer)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> list[PermissionRule]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        raw = data.get("rules") if isinstance(data, dict) else data
        try:
            return _validate_rules(raw, "approvals")
        except ValueError:
            return []

    def save(self, rules: list[PermissionRule]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"rules": rules}, indent=2) + "\n", encoding="utf-8")

    def add(self, rule: PermissionRule) -> None:
        rules = self.load()
        if rule not in rules:
            rules.append(rule)
            self.save(rules)


class PermissionChecker:
    """The gate the loop calls. (Implements loop.PermissionGate.)"""

    def __init__(
        self,
        rules: list[PermissionRule] | None = None,
        prompt: Callable[[ToolUseBlock], Awaitable[PromptAnswer]] | None = None,
        *,
        policies: list[PermissionRule] | None = None,
        approvals: ApprovalStore | None = None,
        hooks: HookManager | None = None,
    ) -> None:
        self.rules: list[PermissionRule] = rules if rules is not None else []
        self.prompt = prompt
        self.policies: list[PermissionRule] = policies if policies is not None else []
        self.approvals = approvals
        self.hooks = hooks

    async def check(self, call: ToolUseBlock) -> bool:
        decision = evaluate(self.rules, call, self.policies)
        if decision == "allow":
            return True
        if decision == "deny":
            return False
        if self.hooks is not None:
            hook = await self.hooks.run(
                "PermissionRequest",
                {"tool": call["name"], "input": call["input"], "subject": subject_of(call)},
                match=call["name"],
                cwd=os.getcwd(),
            )
            if hook.blocked or hook.decision == "deny":
                return False
            if hook.decision == "allow":
                return True
        if self.prompt is None:
            return False

        answer = await self.prompt(call)
        if answer == "always":
            rule: PermissionRule = {"tool": call["name"], "pattern": subject_of(call), "decision": "allow"}
            self.rules.append(rule)
            if self.approvals is not None:
                self.approvals.add(rule)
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
        *,
        policies: list[PermissionRule] | None = None,
        approvals: ApprovalStore | None = None,
        hooks: HookManager | None = None,
    ) -> None:
        self.level: PermissionLevel = level
        self.ctx = ctx
        self.rules: list[PermissionRule] = rules if rules is not None else []
        self.prompt = prompt
        self.policies: list[PermissionRule] = policies if policies is not None else []
        self.approvals = approvals
        self.hooks = hooks

    async def check(self, call: ToolUseBlock) -> bool:
        decision = evaluate(self.rules, call, self.policies)
        if decision == "deny":
            return False
        if level_decision(self.level, call, self.ctx) == "allow" or decision == "allow":
            return True
        if self.hooks is not None:
            hook = await self.hooks.run(
                "PermissionRequest",
                {"tool": call["name"], "input": call["input"], "subject": subject_of(call)},
                match=call["name"],
                cwd=self.ctx.cwd,
            )
            if hook.blocked or hook.decision == "deny":
                return False
            if hook.decision == "allow":
                return True
        if self.prompt is None:
            return False
        answer = await self.prompt(call)
        if answer == "always":
            rule: PermissionRule = {"tool": call["name"], "pattern": subject_of(call), "decision": "allow"}
            self.rules.append(rule)
            if self.approvals is not None:
                self.approvals.add(rule)
            return True
        return answer == "once"
