from __future__ import annotations

from haaarrr.safety import classify_command, classify_simple, split_command


def test_5_2a_split() -> None:
    assert split_command("ls -la") == [["ls", "-la"]]
    assert split_command("cat a.txt | grep foo") == [["cat", "a.txt"], ["grep", "foo"]]
    assert split_command("make && make test; echo done") == [["make"], ["make", "test"], ["echo", "done"]]


def test_5_2a_quotes_protect_separators() -> None:
    assert split_command("echo 'a | b'") == [["echo", "a | b"]]


def test_5_2b_simple() -> None:
    assert classify_simple(["ls", "-la"]) == "safe"
    assert classify_simple(["rm", "-rf", "x"]) == "risky"
    assert classify_simple(["python", "x.py"]) == "unknown"
    assert classify_simple(["git", "status"]) == "safe"
    assert classify_simple(["git", "push", "--force"]) == "risky"
    assert classify_simple(["git", "commit"]) == "unknown"


def test_5_2b_redirects_and_find() -> None:
    assert classify_simple(["echo", "hi", ">", "f.txt"]) == "risky"
    assert classify_simple(["echo", "hi", ">", "/dev/null"]) == "safe"
    assert classify_simple(["find", ".", "-delete"]) == "risky"
    assert classify_simple(["find", ".", "-name", "*.py"]) == "safe"


def test_5_2c_whole_line() -> None:
    assert classify_command("ls | wc -l") == "safe"
    assert classify_command("ls && rm -rf build") == "risky"
    assert classify_command("ls && python x.py") == "unknown"
    assert classify_command("") == "unknown"
    assert classify_command("echo 'unclosed") == "unknown"
