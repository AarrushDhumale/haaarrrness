from __future__ import annotations

from typing import Any

from haaarrr.explain import describe_tool_call, explain_command, summarize_result
from haaarrr.types import ToolResultBlock, ToolUseBlock


def call(name: str, input: dict[str, Any] | None = None) -> ToolUseBlock:
    return {"type": "tool_use", "id": "t", "name": name, "input": input or {}}


def res(content: str, error: bool = False) -> ToolResultBlock:
    r: ToolResultBlock = {"type": "tool_result", "tool_use_id": "t", "content": content}
    if error:
        r["is_error"] = True
    return r


def test_6_1a_read() -> None:
    assert describe_tool_call(call("read_file", {"path": "a.py"})) == "Reading a.py"
    assert describe_tool_call(call("read_file", {"path": "a.py", "offset": 10, "limit": 5})) == "Reading lines 10-14 of a.py"
    assert describe_tool_call(call("read_file", {"path": "a.py", "offset": 10})) == "Reading a.py from line 10"


def test_6_1a_others() -> None:
    assert describe_tool_call(call("list_files")) == "Listing files matching **/* in ."
    assert describe_tool_call(call("grep", {"pattern": "foo"})) == "Searching for 'foo'"
    assert describe_tool_call(call("grep", {"pattern": "foo", "path": "src"})) == "Searching for 'foo' in src"
    assert describe_tool_call(call("write_file", {"path": "a", "content": "hello"})) == "Writing 5 characters to a"
    assert describe_tool_call(call("edit_file", {"path": "a"})) == "Editing a: replacing one block of text"
    assert describe_tool_call(call("edit_file", {"path": "a", "replace_all": True})) == "Editing a: replacing every match"
    assert describe_tool_call(call("bash", {"command": "ls\nmore"})) == "Running shell command: ls"
    assert describe_tool_call(call("zzz")) == "Calling zzz"


def test_6_1a_malformed_never_raises() -> None:
    assert isinstance(describe_tool_call(call("read_file")), str)
    assert isinstance(describe_tool_call(call("bash")), str)


def test_6_1b_explain_pipeline() -> None:
    parts = explain_command("grep -r -n foo src | wc -l")
    assert [p.program for p in parts] == ["grep", "wc"]
    assert parts[0].meaning == "searches text for a pattern"
    assert parts[0].flags == ["-r: search folders recursively", "-n: show line numbers"]
    assert parts[0].args == ["-r", "-n", "foo", "src"]
    assert parts[0].risk == "safe"


def test_6_1b_risk_and_unknown() -> None:
    parts = explain_command("rm -r build")
    assert parts[0].risk == "risky" and "DELETES" in parts[0].meaning
    assert parts[0].flags == ["-r: delete folders and everything inside"]
    assert explain_command("frobnicate x")[0].meaning == "unknown program"
    assert explain_command("echo 'oops") == []


def test_6_2_summaries() -> None:
    assert summarize_result(call("read_file"), res("1\ta\n2\tb")) == "Read 2 lines"
    assert summarize_result(call("read_file"), res("(empty file)")) == "File is empty"
    assert summarize_result(call("list_files"), res("a\nb\nc")) == "Found 3 files"
    assert summarize_result(call("list_files"), res("No files found.")) == "No files found."
    assert summarize_result(call("grep"), res("a:1:x\nb:2:y")) == "2 matching lines"
    assert summarize_result(call("grep"), res("No matches found.")) == "No matches found."
    assert summarize_result(call("bash"), res("hi")) == "Command finished"
    assert summarize_result(call("bash"), res("oops\n[exit code 2]")) == "Command failed (exit code 2)"
    assert summarize_result(call("bash"), res("x [timed out after 5s]")) == "Command timed out"
    assert summarize_result(call("write_file"), res("Wrote a.py\nmore")) == "Wrote a.py"
    assert summarize_result(call("zzz"), res("x")) == "Done"
    assert summarize_result(call("bash"), res("Permission denied.\nbecause", True)) == "Failed: Permission denied."
