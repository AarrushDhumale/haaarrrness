"""bash.py: run shell commands.   [YOU: 1.5d, 2.3b]

The most powerful AND most dangerous tool. pi ships with basically
read/write/edit/bash and nothing else: bash can do the rest.

READ: Python docs "asyncio subprocesses" (asyncio.create_subprocess_exec)
"""

from __future__ import annotations

from typing import Any

from haaarrr.tools.tool import ToolContext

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
        raise NotImplementedError("TODO(1.5d): bash")


bash_tool = BashTool()
