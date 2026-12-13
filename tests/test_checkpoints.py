from __future__ import annotations

import os
from typing import Any

import pytest

from haaarrr.checkpoints import CheckpointedTool, CheckpointStore
from haaarrr.tools.tool import ToolContext, ToolError
from tests.helpers import temp_dir


def test_5_4a_snapshot_existing_and_missing() -> None:
    d = temp_dir()
    p = os.path.join(d, "a.txt")
    s = CheckpointStore()
    s.snapshot(p)
    assert s.stack[-1].content is None
    open(p, "w").write("v1")
    s.snapshot(p)
    assert s.stack[-1].content == b"v1"


def test_5_4b_undo_restores_and_removes() -> None:
    d = temp_dir()
    a, b = os.path.join(d, "a.txt"), os.path.join(d, "b.txt")
    open(a, "w").write("v1")
    s = CheckpointStore()
    s.snapshot(a)
    open(a, "w").write("v2")
    s.snapshot(b)
    open(b, "w").write("new")
    assert s.undo() == "Removed new file b.txt"
    assert not os.path.exists(b)
    assert s.undo() == "Restored a.txt"
    assert open(a).read() == "v1"
    assert s.undo() is None


class Writer:
    name = "write_file"
    description = "w"
    input_schema: dict[str, Any] = {"type": "object"}
    read_only = False

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        if self.fail:
            raise ToolError("nope")
        open(os.path.join(ctx.cwd, input["path"]), "w").write(input["content"])
        return "ok"


async def test_5_4c_wrapper_snapshots_before_write() -> None:
    d = temp_dir()
    store = CheckpointStore()
    tool = CheckpointedTool(Writer(), store)
    ctx = ToolContext(cwd=d)
    assert await tool.execute({"path": "a.txt", "content": "x"}, ctx) == "ok"
    assert len(store.stack) == 1
    store.undo()
    assert not os.path.exists(os.path.join(d, "a.txt"))


async def test_5_4c_failed_write_leaves_no_snapshot() -> None:
    d = temp_dir()
    store = CheckpointStore()
    tool = CheckpointedTool(Writer(fail=True), store)
    with pytest.raises(ToolError):
        await tool.execute({"path": "a.txt", "content": "x"}, ToolContext(cwd=d))
    assert store.stack == []
