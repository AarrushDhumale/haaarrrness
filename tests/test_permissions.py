from __future__ import annotations

from typing import Any

from haaarrr.permissions import PermissionChecker, PermissionRule, PromptAnswer, evaluate, match_pattern, subject_of
from haaarrr.types import ToolUseBlock


def call(name: str, input: dict[str, Any] | None = None) -> ToolUseBlock:
    return {"type": "tool_use", "id": "t", "name": name, "input": input or {}}


def bash(command: str) -> ToolUseBlock:
    return call("bash", {"command": command})


def test_2_4a_subject_of() -> None:
    assert subject_of(bash("ls -la")) == "ls -la"
    assert subject_of(call("read_file", {"path": "a.ts"})) == "a.ts"
    assert subject_of(call("write_file", {"path": "b.ts", "content": "x"})) == "b.ts"
    assert subject_of(call("edit_file", {"path": "c.ts"})) == "c.ts"
    assert subject_of(call("list_files", {"path": "src"})) == "src"
    assert subject_of(call("grep", {"pattern": "TODO"})) == "TODO"
    assert subject_of(call("mystery", {"x": 1})) == ""
    assert subject_of(call("list_files")) == ""


def test_2_4b_literal_and_wildcard() -> None:
    assert match_pattern("git status", "git status")
    assert match_pattern("git *", "git status")
    assert not match_pattern("git *", "git")
    assert match_pattern("*", "")
    assert match_pattern("src/*.ts", "src/a.ts")
    assert match_pattern("*.env*", "config/.env.local")


def test_2_4b_whole_string_match() -> None:
    assert not match_pattern("git *", "sudo git push")
    assert not match_pattern("ls", "ls; rm -rf /")


def test_2_4b_regex_specials_are_literal() -> None:
    assert not match_pattern("a.b", "axb")
    assert match_pattern("(x)+", "(x)+")
    assert match_pattern("$HOME", "$HOME")


def test_2_4b_star_crosses_newlines() -> None:
    assert match_pattern("echo *", "echo a\nb")


def test_2_4c_defaults() -> None:
    assert evaluate([], call("read_file", {"path": "a"})) == "allow"
    assert evaluate([], call("grep", {"pattern": "a"})) == "allow"
    assert evaluate([], call("list_files")) == "allow"
    assert evaluate([], bash("ls")) == "ask"
    assert evaluate([], call("write_file", {"path": "a"})) == "ask"


def test_2_4c_rules_match_by_tool_and_pattern() -> None:
    rules: list[PermissionRule] = [{"tool": "bash", "pattern": "git *", "decision": "allow"}]
    assert evaluate(rules, bash("git status")) == "allow"
    assert evaluate(rules, bash("rm -rf /")) == "ask"


def test_2_4c_no_pattern_and_star_tool() -> None:
    assert evaluate([{"tool": "write_file", "decision": "allow"}], call("write_file", {"path": "x"})) == "allow"
    assert evaluate([{"tool": "*", "decision": "deny"}], call("read_file", {"path": "x"})) == "deny"


def test_2_4c_deny_beats_allow_beats_ask() -> None:
    rules: list[PermissionRule] = [
        {"tool": "bash", "decision": "ask"},
        {"tool": "bash", "pattern": "git *", "decision": "allow"},
        {"tool": "bash", "pattern": "git push*", "decision": "deny"},
    ]
    assert evaluate(rules, bash("git push origin main")) == "deny"
    assert evaluate(rules, bash("git log")) == "allow"
    assert evaluate(rules, bash("make")) == "ask"


def test_2_4c_rules_can_force_read_only_tools_to_ask() -> None:
    rules: list[PermissionRule] = [{"tool": "read_file", "pattern": "*.env", "decision": "ask"}]
    assert evaluate(rules, call("read_file", {"path": ".env"})) == "ask"


async def test_2_4d_allow_deny_without_prompting() -> None:
    asked = 0

    async def prompt(c: ToolUseBlock) -> PromptAnswer:
        nonlocal asked
        asked += 1
        return "once"

    pc = PermissionChecker([{"tool": "bash", "pattern": "rm *", "decision": "deny"}], prompt)
    assert await pc.check(call("read_file", {"path": "a"})) is True
    assert await pc.check(bash("rm -rf x")) is False
    assert asked == 0


async def test_2_4d_ask_once_or_deny() -> None:
    answer: PromptAnswer = "once"

    async def prompt(c: ToolUseBlock) -> PromptAnswer:
        return answer

    pc = PermissionChecker([], prompt)
    assert await pc.check(bash("make")) is True
    answer = "deny"
    assert await pc.check(bash("make")) is False


async def test_2_4d_always_adds_allow_rule_for_exact_subject() -> None:
    asked = 0

    async def prompt(c: ToolUseBlock) -> PromptAnswer:
        nonlocal asked
        asked += 1
        return "always"

    pc = PermissionChecker([], prompt)
    assert await pc.check(bash("npm test")) is True
    assert await pc.check(bash("npm test")) is True
    assert asked == 1
    assert {"tool": "bash", "pattern": "npm test", "decision": "allow"} in pc.rules


async def test_2_4d_no_prompt_means_ask_is_no() -> None:
    pc = PermissionChecker()
    assert await pc.check(bash("make")) is False
    assert await pc.check(call("grep", {"pattern": "x"})) is True
