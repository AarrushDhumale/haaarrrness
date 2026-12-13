from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from haaarrr.tools.edit_file import edit_file_tool
from haaarrr.tools.list_files import LIST_LIMIT, list_files_tool
from haaarrr.tools.read_file import read_file_tool
from haaarrr.tools.tool import ToolContext, ToolError, new_tool_context
from haaarrr.tools.write_file import write_file_tool
from tests.helpers import temp_dir


class Env:
    def __init__(self) -> None:
        self.dir = Path(temp_dir())
        self.ctx: ToolContext = new_tool_context(str(self.dir))

    def put(self, rel: str, content: str = "") -> None:
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    def read(self, rel: str) -> str:
        return (self.dir / rel).read_text(encoding="utf-8")


@pytest.fixture
def env() -> Iterator[Env]:
    yield Env()


# ── read_file (1.5b) ─────────────────────────────────────────────────────────


async def test_1_5b_numbers_lines_like_cat_n(env: Env) -> None:
    env.put("a.txt", "one\ntwo\nthree")
    assert await read_file_tool.execute({"path": "a.txt"}, env.ctx) == "     1\tone\n     2\ttwo\n     3\tthree"


async def test_1_5b_offset_and_limit_with_continuation_hint(env: Env) -> None:
    env.put("a.txt", "\n".join(["l1", "l2", "l3", "l4", "l5"]))
    out = await read_file_tool.execute({"path": "a.txt", "offset": 2, "limit": 2}, env.ctx)
    assert out == "     2\tl2\n     3\tl3\n... (2 more lines; use offset=4 to continue)"


async def test_1_5b_records_read_in_ctx(env: Env) -> None:
    env.put("a.txt", "x")
    await read_file_tool.execute({"path": "a.txt"}, env.ctx)
    assert str(env.dir / "a.txt") in env.ctx.read_files


async def test_1_5b_empty_file(env: Env) -> None:
    env.put("e.txt", "")
    assert await read_file_tool.execute({"path": "e.txt"}, env.ctx) == "(empty file)"


async def test_1_5b_missing_directory_outside_raise_tool_error(env: Env) -> None:
    (env.dir / "sub").mkdir()
    with pytest.raises(ToolError, match="File not found: nope.txt"):
        await read_file_tool.execute({"path": "nope.txt"}, env.ctx)
    with pytest.raises(ToolError):
        await read_file_tool.execute({"path": "sub"}, env.ctx)
    with pytest.raises(ToolError):
        await read_file_tool.execute({"path": "../x"}, env.ctx)


# ── list_files (1.5c) ────────────────────────────────────────────────────────


async def test_1_5c_lists_recursively_sorted_ignoring_junk(env: Env) -> None:
    for rel in ["b.ts", "a.md", "src/c.ts", ".env.example", "node_modules/pkg/index.js", ".git/HEAD", "__pycache__/x.pyc"]:
        env.put(rel)
    assert await list_files_tool.execute({}, env.ctx) == "\n".join([".env.example", "a.md", "b.ts", "src/c.ts"])


async def test_1_5c_pattern_and_path(env: Env) -> None:
    for rel in ["src/a.ts", "src/b.js", "src/deep/c.ts"]:
        env.put(rel)
    assert await list_files_tool.execute({"pattern": "**/*.ts"}, env.ctx) == "src/a.ts\nsrc/deep/c.ts"
    assert await list_files_tool.execute({"path": "src/deep"}, env.ctx) == "src/deep/c.ts"


async def test_1_5c_no_matches(env: Env) -> None:
    assert await list_files_tool.execute({}, env.ctx) == "No files found."


async def test_1_5c_caps_output(env: Env) -> None:
    for i in range(LIST_LIMIT + 7):
        env.put(f"f{i:04d}.txt")
    lines = (await list_files_tool.execute({}, env.ctx)).split("\n")
    assert len(lines) == LIST_LIMIT + 1
    assert lines[-1] == "... (7 more files not shown)"


# ── write_file (2.1a) ────────────────────────────────────────────────────────


async def test_2_1a_creates_new_files_and_parent_dirs(env: Env) -> None:
    out = await write_file_tool.execute({"path": "deep/new/x.txt", "content": "héllo"}, env.ctx)
    assert env.read("deep/new/x.txt") == "héllo"
    assert out == "Wrote 6 bytes to deep/new/x.txt"
    assert str(env.dir / "deep/new/x.txt") in env.ctx.read_files


async def test_2_1a_refuses_to_overwrite_unread_file(env: Env) -> None:
    env.put("x.txt", "original")
    with pytest.raises(ToolError):
        await write_file_tool.execute({"path": "x.txt", "content": "new"}, env.ctx)
    assert env.read("x.txt") == "original"


async def test_2_1a_overwrites_after_reading(env: Env) -> None:
    env.put("x.txt", "original")
    await read_file_tool.execute({"path": "x.txt"}, env.ctx)
    await write_file_tool.execute({"path": "x.txt", "content": "new"}, env.ctx)
    assert env.read("x.txt") == "new"


async def test_2_1a_path_jail(env: Env) -> None:
    with pytest.raises(ToolError):
        await write_file_tool.execute({"path": "../escape.txt", "content": "x"}, env.ctx)


# ── edit_file (2.1b) ─────────────────────────────────────────────────────────


async def read_it(env: Env, rel: str) -> None:
    await read_file_tool.execute({"path": rel}, env.ctx)


async def test_2_1b_replaces_unique_string(env: Env) -> None:
    env.put("a.ts", "const x = 1;\nconst y = 2;\n")
    await read_it(env, "a.ts")
    out = await edit_file_tool.execute({"path": "a.ts", "old_string": "x = 1", "new_string": "x = 42"}, env.ctx)
    assert out == "Edited a.ts (1 replacement)"
    assert env.read("a.ts") == "const x = 42;\nconst y = 2;\n"


async def test_2_1b_must_read_first(env: Env) -> None:
    env.put("a.ts", "abc")
    with pytest.raises(ToolError, match="(?i)read"):
        await edit_file_tool.execute({"path": "a.ts", "old_string": "a", "new_string": "b"}, env.ctx)


async def test_2_1b_error_cases(env: Env) -> None:
    env.put("a.ts", "foo foo bar")
    await read_it(env, "a.ts")

    async def e(**over: Any) -> str:
        args: dict[str, Any] = {"path": "a.ts", "old_string": "x", "new_string": "y"}
        args.update(over)
        return await edit_file_tool.execute(args, env.ctx)

    with pytest.raises(ToolError):
        await e(path="missing.ts")
    with pytest.raises(ToolError, match="not found"):
        await e(old_string="zzz")
    with pytest.raises(ToolError, match="2 times"):
        await e(old_string="foo")
    with pytest.raises(ToolError):
        await e(old_string="bar", new_string="bar")
    with pytest.raises(ToolError):
        await e(old_string="")
    assert env.read("a.ts") == "foo foo bar"


async def test_2_1b_replace_all(env: Env) -> None:
    env.put("a.ts", "foo foo bar foo")
    await read_it(env, "a.ts")
    out = await edit_file_tool.execute(
        {"path": "a.ts", "old_string": "foo", "new_string": "baz", "replace_all": True}, env.ctx
    )
    assert out == "Edited a.ts (3 replacements)"
    assert env.read("a.ts") == "baz baz bar baz"


async def test_2_1b_backslashes_and_dollars_are_literal(env: Env) -> None:
    env.put("a.ts", "price = X")
    await read_it(env, "a.ts")
    await edit_file_tool.execute({"path": "a.ts", "old_string": "X", "new_string": "\\1 and $& and \\n"}, env.ctx)
    assert env.read("a.ts") == "price = \\1 and $& and \\n"
