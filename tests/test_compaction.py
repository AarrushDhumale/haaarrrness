from __future__ import annotations

import copy
from typing import Any

from haaarrr.agent.compaction import (
    COMPACTION_REQUEST,
    CompactOptions,
    compact,
    estimate_tokens,
    should_compact,
    split_for_compaction,
    truncate_tool_results,
)
from haaarrr.types import Message, user_text
from tests.helpers import FakeProvider, Scripted


def say(t: str) -> Message:
    return {"role": "assistant", "content": [{"type": "text", "text": t}]}


def use_tool(id: str) -> Message:
    return {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "plan", "signature": "sig"},
            {"type": "tool_use", "id": id, "name": "bash", "input": {"command": "ls"}},
        ],
    }


def result(id: str, content: str) -> Message:
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": id, "content": content}]}


def test_4_2a_estimate_tokens() -> None:
    assert estimate_tokens([]) == 0
    assert estimate_tokens([user_text("abcd")]) == 1
    assert estimate_tokens([user_text("abcde")]) == 2
    # thinking "plan"(4) + "bash"(4) + '{"command":"ls"}'(16) = 24 -> 6
    assert estimate_tokens([use_tool("t")]) == 6
    assert estimate_tokens([result("t", "x" * 40)]) == 10


def test_4_2a_should_compact_uses_threshold() -> None:
    msgs = [user_text("x" * 400)]  # 100 tokens
    assert should_compact(msgs, 200) is False
    assert should_compact(msgs, 130) is True


def test_4_2b_truncates_big_results_except_last_message_without_mutating() -> None:
    big = "y" * 1000
    msgs = [user_text("go"), use_tool("a"), result("a", big), use_tool("b"), result("b", big)]
    before = copy.deepcopy(msgs)
    out = truncate_tool_results(msgs, 100)
    assert msgs == before
    first: Any = out[2]["content"][0]
    assert len(first["content"]) < 200
    assert "characters truncated" in first["content"]
    last: Any = out[4]["content"][0]
    assert last["content"] == big
    assert out[0] == msgs[0]


HISTORY: list[Message] = [
    user_text("task 1"),  # 0
    use_tool("a"),  # 1
    result("a", "r"),  # 2
    say("done 1"),  # 3
    user_text("task 2"),  # 4
    use_tool("b"),  # 5
    result("b", "r"),  # 6
    say("done 2"),  # 7
]


def test_4_2c_recent_starts_at_real_user_message() -> None:
    # length 8, keep_recent 3 -> start at 5 (assistant) -> walk back to 4
    old, recent = split_for_compaction(HISTORY, 3)
    assert old == HISTORY[:4]
    assert recent == HISTORY[4:]


def test_4_2c_never_starts_recent_on_tool_result() -> None:
    # keep_recent 2 -> start at 6 (tool_result) -> walk back to 4
    assert split_for_compaction(HISTORY, 2)[1][0] == user_text("task 2")


def test_4_2c_nothing_to_compact() -> None:
    assert split_for_compaction(HISTORY[:4], 2) == ([], HISTORY[:4])


async def test_4_2d_summarizes_old_and_prepends_to_recent() -> None:
    history = [user_text("task 1"), use_tool("a"), result("a", "r"), say("done 1"), user_text("task 2"), use_tool("b"), result("b", "r")]
    provider = FakeProvider([Scripted(message=say("SUMMARY TEXT"))])
    out = await compact(history, CompactOptions(provider=provider, model="m", tools=[], keep_recent=3))
    assert out is not None
    assert out.summary == "SUMMARY TEXT"

    req = provider.requests[0]
    assert req.messages[:4] == history[:4]
    assert req.messages[-1] == user_text(COMPACTION_REQUEST)

    assert len(out.messages) == 3
    first = out.messages[0]
    assert first["role"] == "user"
    assert first["content"][0] == {"type": "text", "text": "<summary>\nSUMMARY TEXT\n</summary>"}
    assert first["content"][1] == {"type": "text", "text": "task 2"}
    assert not any(b["type"] == "thinking" for b in out.messages[1]["content"])
    assert any(b["type"] == "tool_use" for b in out.messages[1]["content"])


async def test_4_2d_returns_none_when_nothing_old() -> None:
    provider = FakeProvider([])
    assert await compact([user_text("hi"), say("yo")], CompactOptions(provider=provider, model="m")) is None
