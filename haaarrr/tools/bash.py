"""bash.py: run shell commands.   [YOU: 1.5d, 2.3b]

The most powerful AND most dangerous tool. pi ships with basically
read/write/edit/bash and nothing else: bash can do the rest.

READ: Python docs "asyncio subprocesses" (asyncio.create_subprocess_exec)
"""

from __future__ import annotations

import asyncio
import os
import signal
from typing import Any

from haaarrr.sandbox import SandboxUnavailableError, build_sandbox_command
from haaarrr.tools.tool import ToolContext, ToolError
from haaarrr.tools.truncate import truncate_middle

DEFAULT_TIMEOUT_MS = 120_000
MAX_OUTPUT_CHARS = 30_000


class BashTool:
    name = "bash"
    description = (
        "Run a bash command in the project directory and return its output (stdout then stderr) and exit code. "
        f"Commands time out after {DEFAULT_TIMEOUT_MS // 1000}s by default. Don't run interactive commands."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "The bash command to run"},
            "timeout_ms": {"type": "integer", "description": f"Timeout in milliseconds. Default {DEFAULT_TIMEOUT_MS}."},
        },
        "required": ["command"],
    }
    read_only = False

    # TODO(1.5d): Implement execute: run the command, capture output.
    # HINT: proc = await asyncio.create_subprocess_exec("bash", "-c", command, cwd=ctx.cwd,
    #           stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    #       out, err = await proc.communicate()
    # HINT: Output = stdout, then stderr (decode utf-8, errors="replace"). If both are empty: "(no output)".
    # HINT: Non-zero exit: append f"\n[exit code {code}]". A failing command is NOT a ToolError:
    #       the model needs to see the output.
    # HINT: Wrap the final text in truncate_middle(text, MAX_OUTPUT_CHARS).
    #
    # TODO(2.3b): Timeout and abort.
    # HINT: asyncio.wait_for(proc.communicate(), timeout=timeout_ms / 1000). On asyncio.TimeoutError:
    #       proc.kill(), await proc.wait(), and append f"\n[timed out after {timeout_ms}ms]".
    #       You will have lost the partial output: for a better version read the pipes
    #       incrementally into buffers instead of using communicate().
    # HINT: ctx.signal: run a small task that waits on ctx.signal.wait() and kills the process
    #       (cancel that task when the process finishes). Race the two with asyncio.wait(..., return_when=FIRST_COMPLETED).
    # GOTCHA: Killing `bash` doesn't kill grandchildren (e.g. `sleep 100` run by the script).
    #         start_new_session=True puts the child in its own process group so you can
    #         os.killpg(proc.pid, signal.SIGKILL) the lot.
    # TEST: pytest tests/tools/test_shell.py -k bash
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        command = str(input["command"])
        timeout_ms = int(input.get("timeout_ms") or DEFAULT_TIMEOUT_MS)
        try:
            argv = build_sandbox_command(command, ctx.cwd, ctx.sandbox)
        except SandboxUnavailableError as e:
            raise ToolError(str(e)) from None

        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=ctx.cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        communicate = asyncio.create_task(proc.communicate())
        aborter = asyncio.create_task(ctx.signal.wait()) if ctx.signal is not None else None

        timed_out = False
        aborted = False
        try:
            tasks: list[asyncio.Task[Any]] = [communicate]
            if aborter is not None:
                tasks.append(aborter)
            done, _ = await asyncio.wait(
                tasks, timeout=timeout_ms / 1000, return_when=asyncio.FIRST_COMPLETED
            )
            if communicate in done:
                out, err = communicate.result()
            else:
                aborted = aborter is not None and aborter in done
                timed_out = not aborted
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
                try:
                    out, err = await asyncio.wait_for(communicate, timeout=5)
                except asyncio.TimeoutError:
                    out, err = b"", b""
        finally:
            if aborter is not None and not aborter.done():
                aborter.cancel()

        text = out.decode("utf-8", errors="replace") + err.decode("utf-8", errors="replace")
        if not text:
            text = "(no output)"
        if proc.returncode not in (None, 0):
            text += f"\n[exit code {proc.returncode}]"
        if timed_out:
            text += f"\n[timed out after {timeout_ms}ms]"
        if aborted:
            text += "\n[aborted]"
        return truncate_middle(text, MAX_OUTPUT_CHARS)


bash_tool = BashTool()
