"""compaction.py: keep long sessions inside the context window.     [YOU: 4.2]

Every turn re-sends the whole history. Eventually it won't fit (or it gets
slow/expensive, and models get worse at using very long context). Fixes:
  1. Truncate big old tool outputs (cheap, lossy).
  2. Summarize old turns into one message, keep recent turns verbatim.

READ: anthropic.com/engineering/effective-context-engineering-for-ai-agents
      ("Compaction" section)
COMPARE: opencode packages/opencode/src/session/compaction.ts
         pi-mono packages/coding-agent (search "compact")
ALSO SEE: the Claude API has SERVER-SIDE compaction (beta): once yours works,
          read about it and compare trade-offs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from haaarrr.providers.provider import Provider, ProviderRequest, ToolSpec, complete
from haaarrr.tools.truncate import truncate_middle
from haaarrr.types import Message, text_of, user_text


# TODO(4.2a): A rough token estimate: total characters / 4, rounded UP.
# HINT: Count text, thinking text, tool_result content, and for tool_use:
#       name + json.dumps(input, separators=(",", ":")).
# HINT: math.ceil(chars / 4). It's an estimate on purpose. For exact numbers
#       the API has a count_tokens endpoint, and every response reports real usage.
def estimate_tokens(messages: list[Message]) -> int:
    raise NotImplementedError("TODO(4.2a): estimate_tokens")


def should_compact(messages: list[Message], context_window: int, threshold: float = 0.75) -> bool:
    return estimate_tokens(messages) >= context_window * threshold


# TODO(4.2b): Return a NEW list where every tool_result longer than max_chars is
#             shortened with truncate_middle (tools/truncate.py).
# HINT: Leave the LAST message alone: the model hasn't seen those results yet.
# GOTCHA: Don't mutate the input messages. Copy what you change
#         ({**block, "content": ...}); copy.deepcopy is the lazy-but-safe option.
def truncate_tool_results(messages: list[Message], max_chars: int) -> list[Message]:
    raise NotImplementedError("TODO(4.2b): truncate_tool_results")


# TODO(4.2c): Split history into `old` (to summarize) and `recent` (kept verbatim).
# HINT: Start at index max(0, len - keep_recent) and walk BACKWARD until you
#       find a "real" user message: role "user" with NO tool_result blocks.
#       That's where `recent` starts.
# HINT: If you reach index 0 without finding one, there's nothing to compact:
#       return ([], messages).
# GOTCHA: Why the walk? If `recent` started with a tool_result, its tool_use
#         would be in `old` (summarized away) and the API would reject the history.
# Returns (old, recent).
def split_for_compaction(messages: list[Message], keep_recent: int) -> tuple[list[Message], list[Message]]:
    raise NotImplementedError("TODO(4.2c): split_for_compaction")


COMPACTION_REQUEST = """Summarize the conversation so far so that work can continue from your summary alone.
Include: the user's goals, decisions made, files read/changed (with paths), commands run and their results,
errors hit and how they were fixed, and what remains to be done. Be specific and concise."""


@dataclass
class CompactResult:
    summary: str
    messages: list[Message]


@dataclass
class CompactOptions:
    provider: Provider
    model: str
    tools: list[ToolSpec] = field(default_factory=list)
    keep_recent: int = 6
    max_tokens: int = 4000


# TODO(4.2d): Summarize `old`, return the new, shorter history.
# HINT: old, recent = split_for_compaction(messages, opts.keep_recent)
#       If old is empty -> return None (nothing to do).
# HINT: Ask the model: done = await complete(opts.provider, ProviderRequest(model=..., system="You summarize coding sessions.",
#       messages=[*old, user_text(COMPACTION_REQUEST)], tools=opts.tools, max_tokens=...))
#       and take text_of(done["message"]) as the summary.
# HINT: Pass the same `tools`: the old messages contain tool_use blocks, and the
#       model should see the same tool definitions it saw when making them.
# HINT: New history = recent, but with the summary PREPENDED to recent[0]'s
#       content as a text block: "<summary>\n...\n</summary>". (Merging avoids two
#       user messages in a row.)
# GOTCHA: Strip `thinking` blocks from the kept messages: they were produced in a
#         context that no longer exists, and newer models validate that.
# Returns CompactResult(summary=..., messages=...) or None.
# TEST: pytest tests/test_compaction.py
async def compact(messages: list[Message], opts: CompactOptions) -> CompactResult | None:
    raise NotImplementedError("TODO(4.2d): compact")
