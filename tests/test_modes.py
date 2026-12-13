from __future__ import annotations

from haaarrr.agent.system_prompt import BASE_PROMPT
from haaarrr.modes import CHAT_PROMPT, mode_prompt, tools_for_mode
from haaarrr.tools.index import default_registry


def test_5_1a_mode_prompt() -> None:
    assert mode_prompt("chat") == CHAT_PROMPT
    assert mode_prompt("code") == BASE_PROMPT
    assert CHAT_PROMPT != BASE_PROMPT


def test_5_1b_chat_gets_only_read_only_tools() -> None:
    reg = default_registry()
    chat = tools_for_mode("chat", reg)
    assert chat.names() and all(getattr(chat.get(n), "read_only", False) for n in chat.names())
    assert "bash" not in chat.names() and "write_file" not in chat.names()


def test_5_1b_code_keeps_everything() -> None:
    reg = default_registry()
    assert tools_for_mode("code", reg).names() == reg.names()
