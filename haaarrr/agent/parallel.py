"""parallel.py: run independent tool calls at the same time.   [YOU: 10.2]

When the model asks for five read_file calls in one message, running them
one after another wastes wall-clock time. Reads can't conflict, so run them
together. Anything that WRITES (edit, write, bash) must keep its order:
`edit a; run tests` means something different reversed.
"""

from __future__ import annotations

import asyncio

from haaarrr.agent.loop import AgentOptions, execute_tool_call
from haaarrr.types import ToolResultBlock, ToolUseBlock


# TODO(10.2a): Group calls into batches that can run together.
# HINT: Walk the calls in order. A call is "parallel-safe" when its tool exists in opts.tools and
#       tool.read_only is True. Consecutive safe calls share a batch; any unsafe (or unknown) call is
#       a batch of its own.
#       [read, read, edit, read] -> [[read, read], [edit], [read]]
# GOTCHA: do NOT reorder. Moving the last read before the edit would show stale file contents.
def batch_calls(calls: list[ToolUseBlock], opts: AgentOptions) -> list[list[ToolUseBlock]]:
    batches: list[list[ToolUseBlock]] = []
    current: list[ToolUseBlock] = []
    for call in calls:
        tool = opts.tools.get(call["name"])
        safe = tool is not None and bool(getattr(tool, "read_only", False))
        if safe:
            current.append(call)
        else:
            if current:
                batches.append(current)
                current = []
            batches.append([call])
    if current:
        batches.append(current)
    return batches


# TODO(10.2b): Execute all calls; results come back in the ORIGINAL call order.
# HINT: for each batch: results = await asyncio.gather(*(execute_tool_call(c, opts) for c in batch));
#       extend the output list. Batches run one after another.
# HINT: (After it works, change run_turn (1.3b) to call this instead of its own for-loop. The tool_use
#       ids make order matter less to the API, but the model reads results top to bottom.)
async def execute_calls(calls: list[ToolUseBlock], opts: AgentOptions) -> list[ToolResultBlock]:
    results: list[ToolResultBlock] = []
    for batch in batch_calls(calls, opts):
        if len(batch) == 1:
            results.append(await execute_tool_call(batch[0], opts))
        else:
            results.extend(await asyncio.gather(*(execute_tool_call(call, opts) for call in batch)))
    return results
