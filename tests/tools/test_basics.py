from __future__ import annotations

import os

import pytest

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolError
from haaarrr.tools.truncate import truncate_middle

CWD = "/home/me/proj"


def test_1_5a_resolves_relative_paths() -> None:
    assert resolve_in_cwd(CWD, "src/a.ts") == os.path.join(CWD, "src/a.ts")
    assert resolve_in_cwd(CWD, "./src/../b.ts") == os.path.join(CWD, "b.ts")
    assert resolve_in_cwd(CWD, ".") == CWD


def test_1_5a_allows_absolute_paths_inside_project() -> None:
    assert resolve_in_cwd(CWD, "/home/me/proj/x") == "/home/me/proj/x"


@pytest.mark.parametrize("p", ["..", "../other", "src/../../x", "/etc/passwd", "/home/me/proj-evil/x"])
def test_1_5a_rejects_escapes(p: str) -> None:
    with pytest.raises(ToolError):
        resolve_in_cwd(CWD, p)


def test_1_5a_error_message() -> None:
    with pytest.raises(ToolError, match="Path is outside the project: /etc/passwd"):
        resolve_in_cwd(CWD, "/etc/passwd")


def test_1_5a_dotdot_prefixed_file_name_is_fine() -> None:
    assert resolve_in_cwd(CWD, "..foo") == os.path.join(CWD, "..foo")


def test_2_3a_short_strings_unchanged() -> None:
    assert truncate_middle("hello", 10) == "hello"
    assert truncate_middle("0123456789", 10) == "0123456789"


def test_2_3a_keeps_head_and_tail_with_marker() -> None:
    s = "a" * 50 + "b" * 50
    assert truncate_middle(s, 10) == "aaaaa\n\n... [90 characters truncated] ...\n\nbbbbb"


def test_2_3a_odd_max_head_floor_tail_ceil() -> None:
    assert truncate_middle("0123456789ABCDEF", 5) == "01\n\n... [11 characters truncated] ...\n\nDEF"
