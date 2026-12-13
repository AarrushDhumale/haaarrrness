from __future__ import annotations

import asyncio
import shutil
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from haaarrr.tools.bash import MAX_OUTPUT_CHARS, bash_tool
from haaarrr.tools.grep import grep_tool
from haaarrr.tools.tool import ToolContext, ToolError, new_tool_context
from tests.helpers import temp_dir


class Env:
    def __init__(self) -> None:
        self.dir = Path(temp_dir())
        self.ctx: ToolContext = new_tool_context(str(self.dir))


@pytest.fixture
def env() -> Iterator[Env]:
    yield Env()


# ── bash (1.5d) ──────────────────────────────────────────────────────────────


async def test_1_5d_returns_stdout(env: Env) -> None:
    assert await bash_tool.execute({"command": "echo hello"}, env.ctx) == "hello\n"


async def test_1_5d_runs_in_ctx_cwd(env: Env) -> None:
    assert (await bash_tool.execute({"command": "pwd"}, env.ctx)).strip() == str(env.dir)


async def test_1_5d_stderr_after_stdout(env: Env) -> None:
    out = await bash_tool.execute({"command": "echo out; echo err >&2"}, env.ctx)
    assert out.index("out") < out.index("err")


async def test_1_5d_non_zero_exit_reported_not_raised(env: Env) -> None:
    out = await bash_tool.execute({"command": "echo failing; exit 3"}, env.ctx)
    assert "failing" in out
    assert "[exit code 3]" in out


async def test_1_5d_no_output(env: Env) -> None:
    assert await bash_tool.execute({"command": "true"}, env.ctx) == "(no output)"


# ── bash safety (2.3b) ───────────────────────────────────────────────────────


async def test_2_3b_timeout_kills_command(env: Env) -> None:
    t0 = time.monotonic()
    out = await bash_tool.execute({"command": "sleep 10", "timeout_ms": 200}, env.ctx)
    assert time.monotonic() - t0 < 3
    assert "[timed out after 200ms]" in out


async def test_2_3b_abort_signal_kills_command(env: Env) -> None:
    sig = asyncio.Event()
    ctx = new_tool_context(str(env.dir), sig)
    asyncio.get_running_loop().call_later(0.1, sig.set)
    t0 = time.monotonic()
    out = await bash_tool.execute({"command": "sleep 10"}, ctx)
    elapsed = time.monotonic() - t0
    assert isinstance(out, str)  # resolves with whatever output there was; doesn't raise
    assert elapsed >= 0.08  # it really ran until the abort
    assert elapsed < 3  # ...and the abort really killed it


async def test_2_3b_huge_output_truncated(env: Env) -> None:
    out = await bash_tool.execute({"command": "head -c 200000 /dev/zero | tr '\\0' 'x'"}, env.ctx)
    assert len(out) < MAX_OUTPUT_CHARS + 100
    assert "characters truncated" in out


# ── grep (2.2) ───────────────────────────────────────────────────────────────

needs_rg = pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep (rg) is not installed")


@pytest.fixture
def grep_env(env: Env) -> Iterator[Env]:
    (env.dir / "src").mkdir()
    (env.dir / "src/a.ts").write_text("const Foo = 1;\nconst bar = 2;\n")
    (env.dir / "src/b.py").write_text("foo = 3\n")
    yield env


@needs_rg
async def test_2_2_finds_matches_as_path_line_text(grep_env: Env) -> None:
    out = await grep_tool.execute({"pattern": "Foo"}, grep_env.ctx)
    assert out.strip() == "src/a.ts:1:const Foo = 1;"


@needs_rg
async def test_2_2_case_insensitive_and_glob(grep_env: Env) -> None:
    allm = await grep_tool.execute({"pattern": "foo", "case_insensitive": True}, grep_env.ctx)
    assert sorted(allm.strip().split("\n")) == ["src/a.ts:1:const Foo = 1;", "src/b.py:1:foo = 3"]
    py = await grep_tool.execute({"pattern": "foo", "case_insensitive": True, "glob": "*.py"}, grep_env.ctx)
    assert py.strip() == "src/b.py:1:foo = 3"


@needs_rg
async def test_2_2_no_matches(grep_env: Env) -> None:
    assert await grep_tool.execute({"pattern": "nothing_here"}, grep_env.ctx) == "No matches found."


@needs_rg
async def test_2_2_pattern_starting_with_dash_is_not_a_flag(grep_env: Env) -> None:
    (grep_env.dir / "c.txt").write_text("x --version y\n")
    assert "c.txt:1:" in await grep_tool.execute({"pattern": "--version"}, grep_env.ctx)


@needs_rg
async def test_2_2_invalid_regex_is_tool_error(grep_env: Env) -> None:
    with pytest.raises(ToolError):
        await grep_tool.execute({"pattern": "(unclosed"}, grep_env.ctx)
