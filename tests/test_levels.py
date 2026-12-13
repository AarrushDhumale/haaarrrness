from __future__ import annotations

import os
from typing import Any

from haaarrr.permissions import LeveledChecker, PermissionRule, level_decision
from haaarrr.tools.tool import ToolContext
from haaarrr.types import ToolUseBlock
from tests.helpers import temp_dir


def call(name: str, input: dict[str, Any]) -> ToolUseBlock:
    return {"type": "tool_use", "id": "t", "name": name, "input": input}


def test_5_3a_manual_asks_except_reads() -> None:
    ctx = ToolContext(cwd=temp_dir())
    assert level_decision("manual", call("read_file", {"path": "a"}), ctx) == "allow"
    assert level_decision("manual", call("bash", {"command": "ls"}), ctx) == "ask"


def test_5_3a_yolo_allows_all() -> None:
    assert level_decision("yolo", call("bash", {"command": "rm -rf x"}), ToolContext(cwd=temp_dir())) == "allow"


def test_5_3a_auto_safe_bash() -> None:
    ctx = ToolContext(cwd=temp_dir())
    assert level_decision("auto-safe", call("bash", {"command": "ls | wc -l"}), ctx) == "allow"
    assert level_decision("auto-safe", call("bash", {"command": "rm x"}), ctx) == "ask"
    assert level_decision("auto-safe", call("bash", {"command": "python x.py"}), ctx) == "ask"


def test_5_3a_auto_safe_edits() -> None:
    d = temp_dir()
    existing = os.path.join(d, "a.txt")
    open(existing, "w").write("x")
    ctx = ToolContext(cwd=d)
    # existing but unread: ask. new file: allow.
    assert level_decision("auto-safe", call("write_file", {"path": "a.txt"}), ctx) == "ask"
    assert level_decision("auto-safe", call("write_file", {"path": "new.txt"}), ctx) == "allow"
    assert level_decision("auto-safe", call("edit_file", {"path": "a.txt"}), ctx) == "ask"
    ctx.read_files.add(existing)
    assert level_decision("auto-safe", call("edit_file", {"path": "a.txt"}), ctx) == "allow"
    assert level_decision("auto-safe", call("write_file", {"path": "a.txt"}), ctx) == "allow"


def test_5_3a_auto_safe_never_leaves_project() -> None:
    ctx = ToolContext(cwd=temp_dir())
    assert level_decision("auto-safe", call("write_file", {"path": "../out.txt"}), ctx) == "ask"


async def test_5_3b_deny_beats_yolo() -> None:
    ctx = ToolContext(cwd=temp_dir())
    rules: list[PermissionRule] = [{"tool": "bash", "pattern": "rm *", "decision": "deny"}]
    gate = LeveledChecker("yolo", ctx, rules)
    assert await gate.check(call("bash", {"command": "rm x"})) is False
    assert await gate.check(call("bash", {"command": "ls"})) is True


async def test_5_3b_asks_when_level_says_ask() -> None:
    ctx = ToolContext(cwd=temp_dir())
    asked: list[str] = []

    async def prompt(c: ToolUseBlock) -> Any:
        asked.append(c["name"])
        return "once"

    gate = LeveledChecker("manual", ctx, prompt=prompt)
    assert await gate.check(call("bash", {"command": "ls"})) is True
    assert asked == ["bash"]
    assert await LeveledChecker("manual", ctx).check(call("bash", {"command": "ls"})) is False
