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
            elif block["type"] == "image":
                # Image token costs are roughly fixed by size/resolution, not base64 length.
                chars += 4000
    return math.ceil(chars / 4)


def should_compact(messages: list[Message], context_window: int, threshold: float = 0.75) -> bool:
    return estimate_tokens(messages) >= context_window * threshold


def should_compact_budget(
    messages: list[Message], context_window: int, reserve_tokens: int = 16_384
) -> bool:
    """Compact when the history approaches the window, leaving a safety reserve."""
    return estimate_tokens(messages) > max(0, context_window - reserve_tokens)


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


def split_by_tokens(messages: list[Message], keep_recent_tokens: int) -> tuple[list[Message], list[Message]]:
    """Keep the newest user-turn spans that fit in keep_recent_tokens, always on a real user boundary."""
    real_users = [
        index
        for index, message in enumerate(messages)
        if message["role"] == "user" and not any(b["type"] == "tool_result" for b in message["content"])
    ]
    if not real_users:
        return [], messages
    kept_start = real_users[-1]
    total = estimate_tokens(messages[kept_start:])
    for index in range(len(real_users) - 2, -1, -1):
        start = real_users[index]
        end = kept_start
        span_tokens = estimate_tokens(messages[start:end])
        if total + span_tokens > keep_recent_tokens:
            break
        total += span_tokens
        kept_start = start
    if kept_start == 0:
        return [], messages
    return messages[:kept_start], messages[kept_start:]


def collect_file_ops(messages: list[Message]) -> tuple[list[str], list[str]]:
    """Track files read and files modified in a span of messages, preserving first-seen order."""
    read_files: list[str] = []
    modified_files: list[str] = []
    for message in messages:
        for block in message["content"]:
            if block["type"] != "tool_use":
                continue
            path = str(block["input"].get("path") or "")
            if not path:
                continue
            if block["name"] == "read_file" and path not in read_files:
                read_files.append(path)
            elif block["name"] in ("write_file", "edit_file") and path not in modified_files:
                modified_files.append(path)
    return read_files, modified_files


def is_context_overflow_error(error: str | None) -> bool:
    if not error:
        return False
    lowered = error.lower()
    needles = (
        "context length",
        "context_length",
        "context window",
        "maximum context",
        "too many tokens",
        "prompt is too long",
        "token limit",
        "input is too long",
    )
    return any(needle in lowered for needle in needles)


COMPACTION_REQUEST = """Summarize the conversation so far so that work can continue from your summary alone.
Use these Markdown sections and be specific and concise:
## Goal
## Constraints & Preferences
## Progress
### Done
### In Progress
### Blocked
## Key Decisions
## Next Steps
## Critical Context
Include files read/changed with paths, commands run and their results, errors hit and how they were fixed,
and what remains to be done. Mention any earlier summary facts that still matter."""


@dataclass
class CompactResult:
    summary: str
    messages: list[Message]
    read_files: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    tokens_before: int = 0


@dataclass
class CompactOptions:
    provider: Provider
    model: str
    tools: list[ToolSpec] = field(default_factory=list)
    keep_recent: int = 6
    max_tokens: int = 4000
    reserve_tokens: int = 16_384
    keep_recent_tokens: int = 20_000
    use_token_budget: bool = False
    previous_summary: str | None = None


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
    if opts.use_token_budget:
        old, recent = split_by_tokens(messages, opts.keep_recent_tokens)
    else:
        old, recent = split_for_compaction(messages, opts.keep_recent)
    if not old:
        return None
    read_files, modified_files = collect_file_ops(old)
    system = "You summarize coding sessions."
    if opts.previous_summary:
        system += f"\n\nPrevious summary to carry forward:\n{opts.previous_summary}"
    if read_files or modified_files:
        system += "\n\nTracked files:"
        if read_files:
            system += "\nRead: " + ", ".join(read_files)
        if modified_files:
            system += "\nModified: " + ", ".join(modified_files)
    tokens_before = estimate_tokens(messages)
    done = await complete(
        opts.provider,
        ProviderRequest(
            model=opts.model,
            system=system,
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
    return CompactResult(
        summary=summary,
        messages=new_messages,
        read_files=read_files,
        modified_files=modified_files,
        tokens_before=tokens_before,
    )
