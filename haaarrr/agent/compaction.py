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

import copy
import json
import math
from dataclasses import dataclass, field
from typing import Any

from haaarrr.providers.provider import Provider, ProviderRequest, ToolSpec, complete
from haaarrr.tools.truncate import truncate_middle
from haaarrr.types import ContentBlock, Message, text_of, user_text


# TODO(4.2a): A rough token estimate: total characters / 4, rounded UP.
# HINT: Count text, thinking text, tool_result content, and for tool_use:
#       name + json.dumps(input, separators=(",", ":")).
# HINT: math.ceil(chars / 4). It's an estimate on purpose. For exact numbers
#       the API has a count_tokens endpoint, and every response reports real usage.
def estimate_tokens(messages: list[Message]) -> int:
    chars = 0
    for message in messages:
        for block in message["content"]:
            if block["type"] == "text":
                chars += len(block["text"])
            elif block["type"] == "thinking":
                chars += len(block["thinking"])
            elif block["type"] == "tool_result":
                chars += len(block["content"])
            elif block["type"] == "tool_use":
                chars += len(block["name"]) + len(json.dumps(block["input"], separators=(",", ":")))
    return math.ceil(chars / 4)


def should_compact(messages: list[Message], context_window: int, threshold: float = 0.75) -> bool:
    return estimate_tokens(messages) >= context_window * threshold


# TODO(4.2b): Return a NEW list where every tool_result longer than max_chars is
#             shortened with truncate_middle (tools/truncate.py).
# HINT: Leave the LAST message alone: the model hasn't seen those results yet.
# GOTCHA: Don't mutate the input messages. Copy what you change
#         ({**block, "content": ...}); copy.deepcopy is the lazy-but-safe option.
def truncate_tool_results(messages: list[Message], max_chars: int) -> list[Message]:
    out = copy.deepcopy(messages)
    for message in out[:-1]:
        for index, block in enumerate(message["content"]):
            if block["type"] == "tool_result" and len(block["content"]) > max_chars:
                shortened: Any = {**block, "content": truncate_middle(block["content"], max_chars)}
                message["content"][index] = shortened
    return out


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
    start = max(0, len(messages) - keep_recent)
    cut: int | None = None
    for index in range(start, -1, -1):
        message = messages[index]
        if message["role"] == "user" and not any(b["type"] == "tool_result" for b in message["content"]):
            cut = index
            break
    if cut is None or cut == 0:
        return [], messages
    return messages[:cut], messages[cut:]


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
    old, recent = split_for_compaction(messages, opts.keep_recent)
    if not old:
        return None
    done = await complete(
        opts.provider,
        ProviderRequest(
            model=opts.model,
            system="You summarize coding sessions.",
            messages=[*old, user_text(COMPACTION_REQUEST)],
            tools=opts.tools,
            max_tokens=opts.max_tokens,
        ),
    )
    summary = text_of(done["message"]).strip()
    if not summary:
        raise RuntimeError("Compaction produced an empty summary")

    summary_block: ContentBlock = {"type": "text", "text": f"<summary>\n{summary}\n</summary>"}
    new_messages: list[Message] = []
    for index, message in enumerate(recent):
        content: list[ContentBlock] = [b for b in message["content"] if b["type"] != "thinking"]
        if index == 0:
            content = [summary_block, *content]
        new_messages.append({"role": message["role"], "content": content})
    return CompactResult(summary=summary, messages=new_messages)
