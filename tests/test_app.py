"""Integration: build_stack wires stages 5-11 together. These pass once those stages work."""

from __future__ import annotations

import os

from haaarrr.agent.loop import run_turn
from haaarrr.app import build_stack
from haaarrr.skills import BUILTIN_DIR
from haaarrr.types import ToolUseBlock
from haaarrr.ui.commands import SessionState, handle_slash
from tests.helpers import FakeProvider, Scripted, reply, temp_dir


def tool_call(name: str, **inp: object) -> Scripted:
    block: ToolUseBlock = {"type": "tool_use", "id": "t1", "name": name, "input": dict(inp)}
    return Scripted(message={"role": "assistant", "content": [block]}, stop_reason="tool_use")


def stack(state: SessionState | None = None, **kw: object):  # type: ignore[no-untyped-def]
    return build_stack(cwd=temp_dir(), provider=FakeProvider([]), model="big", skill_dirs=[BUILTIN_DIR], state=state, **kw)  # type: ignore[arg-type]


def test_app_code_mode_has_everything() -> None:
    s = stack()
    names = s.options.tools.names()
    for n in ["read_file", "write_file", "edit_file", "bash", "task", "use_skill", "extract"]:
        assert n in names
    assert "Available skills" in s.options.system and "explain-code" in s.options.system
    assert "chat mode" not in s.options.system


def test_app_chat_mode_is_read_only() -> None:
    s = stack(SessionState(mode="chat"))
    names = s.options.tools.names()
    assert "bash" not in names and "write_file" not in names and "task" not in names
    assert "read_file" in names and "use_skill" in names
    assert s.options.system.startswith("You are haaarrr in chat mode")


async def test_app_permission_level_changes_live() -> None:
    s = stack()
    call: ToolUseBlock = {"type": "tool_use", "id": "1", "name": "bash", "input": {"command": "rm -rf x"}}
    assert s.options.permissions is not None
    assert await s.options.permissions.check(call) is False  # manual + no prompt
    assert "Warning" in (handle_slash("/permissions yolo", s.state) or "")
    assert await s.options.permissions.check(call) is True


async def test_app_edit_then_undo() -> None:
    state = SessionState(level="yolo")
    s = stack(state)
    path = os.path.join(s.options.ctx.cwd, "a.txt")
    s.options.provider = FakeProvider([tool_call("write_file", path="a.txt", content="hi"), reply("done")])
    await run_turn([], "make a file", s.options)
    assert os.path.exists(path)
    assert handle_slash("/undo", state) == "Removed new file a.txt"
    assert not os.path.exists(path)


def test_app_local_tier_enables_routing() -> None:
    s = stack(local=(FakeProvider([]), "small"))
    assert s.router is not None and s.routed is not None
    assert s.router.route("summarize").tier == "local"
