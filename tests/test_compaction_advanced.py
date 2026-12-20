from __future__ import annotations

from haaarrr.agent.compaction import (
    COMPACTION_REQUEST,
    CompactOptions,
    collect_file_ops,
    compact,
    is_context_overflow_error,
    should_compact_budget,
    split_by_tokens,
)
from haaarrr.types import Message, user_text
from tests.helpers import FakeProvider, Scripted


def say(text: str) -> Message:
    return {"role": "assistant", "content": [{"type": "text", "text": text}]}


def test_compaction_budget_threshold() -> None:
    msgs = [user_text("x" * 4000)]  # ~1000 tokens
    assert should_compact_budget(msgs, context_window=2000, reserve_tokens=500) is False
    assert should_compact_budget(msgs, context_window=1400, reserve_tokens=500) is True


def test_split_by_tokens_keeps_newest_turns_on_user_boundary() -> None:
    history = [
        user_text("a" * 80),
        say("b" * 80),
        user_text("c" * 80),
        say("d" * 80),
        user_text("e" * 80),
        say("f" * 80),
    ]
    old, recent = split_by_tokens(history, keep_recent_tokens=40)
    assert old == history[:4]
    assert recent == history[4:]
    assert recent[0]["role"] == "user"


def test_split_by_tokens_nothing_when_newest_turn_fills_budget() -> None:
    history = [user_text("a" * 400), say("b" * 400)]
    assert split_by_tokens(history, keep_recent_tokens=10) == ([], history)


def test_collect_file_ops_preserves_order() -> None:
    history: list[Message] = [
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "1", "name": "read_file", "input": {"path": "a.py"}},
                {"type": "tool_use", "id": "2", "name": "write_file", "input": {"path": "b.py", "content": ""}},
                {"type": "tool_use", "id": "3", "name": "edit_file", "input": {"path": "c.py"}},
                {"type": "tool_use", "id": "4", "name": "read_file", "input": {"path": "a.py"}},
            ],
        }
    ]
    reads, modified = collect_file_ops(history)
    assert reads == ["a.py"]
    assert modified == ["b.py", "c.py"]


async def test_compact_token_budget_carries_previous_summary_and_file_ops() -> None:
    history: list[Message] = [
        user_text("task one " + "x" * 100),
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "1", "name": "read_file", "input": {"path": "a.py"}},
                {"type": "tool_use", "id": "2", "name": "write_file", "input": {"path": "b.py", "content": "x"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "1", "content": "a"},
                {"type": "tool_result", "tool_use_id": "2", "content": "wrote"},
            ],
        },
        say("done one"),
        user_text("task two " + "y" * 80),
        say("done two"),
    ]
    provider = FakeProvider([Scripted(message=say("NEW SUMMARY"))])
    result = await compact(
        history,
        CompactOptions(
            provider=provider,
            model="m",
            tools=[],
            use_token_budget=True,
            keep_recent_tokens=40,
            previous_summary="OLD SUMMARY",
            max_tokens=100,
        ),
    )
    assert result is not None
    assert result.summary == "NEW SUMMARY"
    assert result.read_files == ["a.py"]
    assert result.modified_files == ["b.py"]
    assert result.tokens_before > 0
    req = provider.requests[0]
    assert req.messages[-1] == user_text(COMPACTION_REQUEST)
    assert "OLD SUMMARY" in req.system
    assert "Read: a.py" in req.system
    assert "Modified: b.py" in req.system
    assert result.messages[0]["content"][0]["type"] == "text"
    first_block = result.messages[0]["content"][0]
    assert first_block["type"] == "text"
    if first_block["type"] == "text":
        assert "<summary>\nNEW SUMMARY\n</summary>" in first_block["text"]


def test_overflow_error_detection() -> None:
    assert is_context_overflow_error("400: maximum context length exceeded")
    assert is_context_overflow_error("prompt is too long for this model")
    assert not is_context_overflow_error("429: rate limited")
    assert not is_context_overflow_error(None)
