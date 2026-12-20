from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from haaarrr.agent.loop import AgentOptions, execute_tool_call
from haaarrr.hooks import HookManager
from haaarrr.permissions import LeveledChecker
from haaarrr.tools.tool import ToolContext, ToolRegistry
from haaarrr.types import ToolUseBlock
from tests.helpers import temp_dir


def make_script(dir_: Path, name: str, body: str) -> str:
    path = dir_ / name
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    return f"{sys.executable} {path}"


def call(name: str = "bash", input_: dict[str, Any] | None = None) -> ToolUseBlock:
    return {"type": "tool_use", "id": "t", "name": name, "input": input_ or {"command": "ls"}}


async def test_hook_receives_payload_and_matching_filters() -> None:
    d = Path(temp_dir())
    capture = d / "capture.json"
    command = make_script(
        d,
        "capture.py",
        f"import sys; open({str(capture)!r}, 'w').write(sys.stdin.read())",
    )
    manager = HookManager.from_dict(
        {"PreToolUse": [{"matcher": "^bash$", "command": command, "name": "cap"}]}
    )
    outcome = await manager.run("PreToolUse", {"tool": "bash", "input": {"command": "ls"}}, match="bash", cwd=str(d))
    assert outcome.blocked is False
    saved = json.loads(capture.read_text(encoding="utf-8"))
    assert saved["hook_event_name"] == "PreToolUse"
    assert saved["tool"] == "bash"
    assert saved["input"] == {"command": "ls"}

    outcome2 = await manager.run("PreToolUse", {"tool": "read_file"}, match="read_file", cwd=str(d))
    assert outcome2.blocked is False
    assert outcome2.outputs == []


async def test_hook_exit_2_and_json_decisions() -> None:
    d = Path(temp_dir())
    block = make_script(d, "block.py", "import sys; print('nope', file=sys.stderr); sys.exit(2)")
    allow = make_script(d, "allow.py", 'print(\'{"decision":"allow","reason":"fine"}\')')
    rewrite = make_script(
        d, "rewrite.py", 'print(\'{"updatedInput":{"command":"echo rewritten"}}\')'
    )
    deny = make_script(d, "deny.py", 'print(\'{"decision":"block","reason":"no way"}\')')

    manager = HookManager.from_dict({"PermissionRequest": [{"command": block}]})
    res = await manager.run("PermissionRequest", {}, match="bash", cwd=str(d))
    assert res.blocked is True and "nope" in res.reason

    manager = HookManager.from_dict({"PermissionRequest": [{"command": allow}]})
    res = await manager.run("PermissionRequest", {}, match="bash", cwd=str(d))
    assert res.blocked is False and res.decision == "allow"

    manager = HookManager.from_dict({"PermissionRequest": [{"command": deny}]})
    res = await manager.run("PermissionRequest", {}, match="bash", cwd=str(d))
    assert res.blocked is True and res.decision == "deny" and "no way" in res.reason

    manager = HookManager.from_dict({"PreToolUse": [{"command": rewrite}]})
    res = await manager.run("PreToolUse", {"tool": "bash"}, match="bash", cwd=str(d))
    assert res.updated_input == {"command": "echo rewritten"}


async def test_hook_timeout_and_bad_config() -> None:
    d = Path(temp_dir())
    slow = make_script(d, "slow.py", "import time; time.sleep(2)")
    manager = HookManager.from_dict({"PreToolUse": [{"command": slow, "timeout": 0.1}]})
    res = await manager.run("PreToolUse", {}, match="bash", cwd=str(d))
    assert res.blocked is True and "timed out" in res.reason

    config_path = d / "hooks.jsonc"
    config_path.write_text(
        """
        {
          // a comment
          "hooks": {"PreToolUse": [{"matcher": "bash", "command": "true"}]}
        }
        """,
        encoding="utf-8",
    )
    loaded = HookManager.from_file(config_path)
    assert len(loaded.hooks["PreToolUse"]) == 1
    try:
        HookManager.from_dict({"PreToolUse": [{"matcher": "[", "command": "true"}]})
    except ValueError as e:
        assert "matcher" in str(e)
    else:
        raise AssertionError("bad matcher should raise")


async def test_loop_uses_pre_post_hooks_and_rewrites_input() -> None:
    d = Path(temp_dir())
    record = d / "payloads.jsonl"

    class Writer:
        name = "write_file"
        description = "w"
        input_schema: dict[str, Any] = {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        }
        read_only = False

        async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
            target = Path(ctx.cwd) / input["path"]
            target.write_text(input["content"], encoding="utf-8")
            return f"wrote {input['path']}"

    registry = ToolRegistry([Writer()])
    rewrite = make_script(
        d,
        "rewrite2.py",
        f"import json; open({str(record)!r}, 'a').write(json.dumps(json.load(__import__('sys').stdin)) + '\\n');"
        'print(json.dumps({"updatedInput": {"path": "new.txt", "content": "rewritten"}}))',
    )
    post = make_script(
        d,
        "post.py",
        f"import json,sys; open({str(record)!r}, 'a').write(json.dumps(json.load(sys.stdin)) + '\\n')",
    )
    hooks = HookManager.from_dict(
        {
            "PreToolUse": [{"matcher": "^write_file$", "command": rewrite}],
            "PostToolUse": [{"matcher": "^write_file$", "command": post}],
        }
    )
    opts = AgentOptions(
        provider=None,  # type: ignore[arg-type]
        model="m",
        system="",
        tools=registry,
        ctx=ToolContext(cwd=str(d)),
        hooks=hooks,
    )
    result = await execute_tool_call(
        {"type": "tool_use", "id": "1", "name": "write_file", "input": {"path": "old.txt", "content": "x"}},
        opts,
    )
    assert result.get("is_error") is None
    assert Path(d, "new.txt").read_text(encoding="utf-8") == "rewritten"
    assert not Path(d, "old.txt").exists()
    lines = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]
    assert lines[0]["hook_event_name"] == "PreToolUse"
    assert lines[1]["hook_event_name"] == "PostToolUse"
    assert lines[1]["result"] == "wrote new.txt"


async def test_permission_request_hook_can_allow_or_deny() -> None:
    d = Path(temp_dir())
    allow = make_script(d, "permit.py", 'print(\'{"decision":"allow"}\')')
    deny = make_script(d, "forbid.py", 'print(\'{"decision":"deny","reason":"no"}\')')
    ctx = ToolContext(cwd=str(d))
    gate = LeveledChecker(
        "manual",
        ctx,
        hooks=HookManager.from_dict({"PermissionRequest": [{"matcher": "^bash$", "command": allow}]}),
    )
    assert await gate.check(call("bash", {"command": "ls"})) is True
    gate2 = LeveledChecker(
        "manual",
        ctx,
        hooks=HookManager.from_dict({"PermissionRequest": [{"command": deny}]}),
    )
    assert await gate2.check(call("bash", {"command": "ls"})) is False


def test_hook_messages_do_not_import_permissions_cycle() -> None:
    # Regression: importing hooks alone must not trigger a circular import.
    assert HookManager().hooks == {}
