"""context.py: keep the context window small while a turn is still running.   [YOU: 10.4]

Compaction (4.2) runs between turns. But one long turn (fix this bug: 40 tool
calls) can fill the window by itself, and old tool results are the bulk of it:
the model read a 600-line file twenty calls ago and we still send it back
every single time. Three cheap defences:
"""

from __future__ import annotations

import copy
from typing import Any

from haaarrr.agent.compaction import estimate_tokens
from haaarrr.tools.truncate import truncate_middle
from haaarrr.types import Message


# TODO(10.4a): Shorten OLD tool results.
# HINT: Leave the last `keep_recent` messages alone. In earlier messages, any tool_result whose content is
#       longer than max_chars becomes truncate_middle(content, max_chars). Return NEW messages; never mutate.
#       (Similar to 4.2b, but based on message AGE rather than "everything but the last message".)
def trim_stale_results(messages: list[Message], keep_recent: int = 6, max_chars: int = 800) -> list[Message]:
    out = copy.deepcopy(messages)
    cutoff = max(0, len(out) - keep_recent)
    for message in out[:cutoff]:
        for index, block in enumerate(message["content"]):
            if block["type"] == "tool_result" and len(block["content"]) > max_chars:
                shortened: Any = {**block, "content": truncate_middle(block["content"], max_chars)}
                message["content"][index] = shortened
    return out


# TODO(10.4b): Replace repeated reads of the same unchanged file.
# HINT: Pass 1: map tool_use id -> path for read_file tool_use blocks (assistant messages).
#       Pass 2: for each tool_result belonging to a read_file, group by (path, content).
#       Within a group with more than one member, every result EXCEPT THE LAST becomes
#       f"(unchanged: see the later read of {path})".
#       If the file changed between reads the contents differ, so they are NOT in the same group: correct!
# HINT: Return new messages, leave the input alone.
def dedupe_reads(messages: list[Message]) -> list[Message]:
    read_paths: dict[str, str] = {}
    for message in messages:
        for block in message["content"]:
            if block["type"] == "tool_use" and block["name"] == "read_file":
                path = block["input"].get("path")
                if isinstance(path, str):
                    read_paths[block["id"]] = path

    occurrences: list[tuple[int, int, str, str]] = []
    for msg_index, message in enumerate(messages):
        for block_index, block in enumerate(message["content"]):
            if block["type"] != "tool_result":
                continue
            path = read_paths.get(block["tool_use_id"])
            if path is not None:
                occurrences.append((msg_index, block_index, path, block["content"]))

    groups: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for msg_index, block_index, path, content in occurrences:
        groups.setdefault((path, content), []).append((msg_index, block_index))
    replacements: dict[tuple[int, int], str] = {}
    for (path, _content), locations in groups.items():
        if len(locations) > 1:
            for msg_index, block_index in locations[:-1]:
                replacements[(msg_index, block_index)] = f"(unchanged: see the later read of {path})"
    if not replacements:
        return copy.deepcopy(messages)
    out = copy.deepcopy(messages)
    for (msg_index, block_index), replacement in replacements.items():
        block = out[msg_index]["content"][block_index]
        if block["type"] == "tool_result":
            updated: Any = {**block, "content": replacement}
            out[msg_index]["content"][block_index] = updated
    return out


# TODO(10.4c): Should we compact right now, mid-turn?
# HINT: estimate_tokens(messages) (your 4.2a) >= threshold * context_window.
def should_compact_mid_turn(messages: list[Message], context_window: int, threshold: float = 0.8) -> bool:
    return estimate_tokens(messages) >= threshold * context_window

