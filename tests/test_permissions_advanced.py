from __future__ import annotations

from typing import Any

import pytest

from haaarrr.permissions import (
    ApprovalStore,
    LeveledChecker,
    PermissionChecker,
    PermissionRule,
    evaluate,
    load_permission_config,
)
from haaarrr.tools.tool import ToolContext
from haaarrr.types import ToolUseBlock
from tests.helpers import temp_dir


def call(name: str, input: dict[str, Any] | None = None) -> ToolUseBlock:
    return {"type": "tool_use", "id": "t", "name": name, "input": input or {}}


def bash(command: str) -> ToolUseBlock:
    return call("bash", {"command": command})


def test_hard_deny_policy_beats_allow_and_yolo() -> None:
    rules: list[PermissionRule] = [{"tool": "bash", "pattern": "*", "decision": "allow"}]
    policies: list[PermissionRule] = [{"tool": "bash", "pattern": "rm *", "decision": "deny"}]
    assert evaluate(rules, bash("rm -rf x"), policies) == "deny"
    assert evaluate(rules, bash("ls"), policies) == "allow"


async def test_leveled_checker_policy_denies_even_yolo() -> None:
    ctx = ToolContext(cwd=temp_dir())
    rules: list[PermissionRule] = [{"tool": "bash", "pattern": "*", "decision": "allow"}]
    policies: list[PermissionRule] = [{"tool": "bash", "pattern": "rm *", "decision": "deny"}]
    gate = LeveledChecker("yolo", ctx, rules, policies=policies)
    assert await gate.check(bash("ls")) is True
    assert await gate.check(bash("rm -rf x")) is False


async def test_saved_approvals_are_durable_and_deduplicated() -> None:
    store = ApprovalStore(f"{temp_dir()}/sub/approvals.json")
    assert store.load() == []

    async def always(call_obj: ToolUseBlock) -> str:
        return "always"

    pc = PermissionChecker([], always, approvals=store)  # type: ignore[arg-type]
    assert await pc.check(bash("npm test")) is True
    assert await pc.check(bash("npm test")) is True
    rule: PermissionRule = {"tool": "bash", "pattern": "npm test", "decision": "allow"}
    assert store.load() == [rule]

    # A brand-new checker with only the persisted approvals allows without prompting.
    loaded = ApprovalStore(store.path).load()
    pc2 = PermissionChecker(loaded)
    assert await pc2.check(bash("npm test")) is True
    assert await pc2.check(bash("npm publish")) is False


def test_load_permission_config_jsonc_rules_and_policies() -> None:
    path = f"{temp_dir()}/permissions.jsonc"
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            """
            {
              // safe inspection allowed
              "rules": [{"tool": "bash", "pattern": "git status*", "decision": "allow"}],
              "policies": [{"tool": "*", "pattern": "*.env", "decision": "deny"}]
            }
            """
        )
    rules, policies = load_permission_config(path)
    assert rules == [{"tool": "bash", "pattern": "git status*", "decision": "allow"}]
    assert policies == [{"tool": "*", "pattern": "*.env", "decision": "deny"}]
    assert load_permission_config(f"{temp_dir()}/missing.json") == ([], [])


def test_load_permission_config_rejects_bad_rule() -> None:
    path = f"{temp_dir()}/bad.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"rules": [{"tool": "bash", "decision": "maybe"}]}')
    with pytest.raises(ValueError):
        load_permission_config(path)
