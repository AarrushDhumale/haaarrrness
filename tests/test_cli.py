from __future__ import annotations

import pytest

from haaarrr.cli import CliArgs, parse_args


def test_1_1a_defaults() -> None:
    assert parse_args([]) == CliArgs()


def test_1_1a_short_and_long_flags() -> None:
    assert parse_args(["-p", "fix it", "--json", "-m", "claude-x", "--yolo"]) == CliArgs(
        prompt="fix it", json=True, model="claude-x", yolo=True
    )
    a = parse_args(["--print", "a", "--model", "b", "--resume", "id1"])
    assert (a.prompt, a.model, a.resume) == ("a", "b", "id1")
    assert parse_args(["-c"]).continue_last is True
    assert parse_args(["--continue"]).continue_last is True
    assert parse_args(["-r", "x"]).resume == "x"
    assert parse_args(["-h"]).help is True
    assert parse_args(["--help"]).help is True


def test_1_1a_errors() -> None:
    with pytest.raises(ValueError, match="Missing value for -p"):
        parse_args(["-p"])
    with pytest.raises(ValueError, match="Missing value for --model"):
        parse_args(["--model"])
    with pytest.raises(ValueError, match="Unknown option: --wat"):
        parse_args(["--wat"])


def test_5_cli_new_flags() -> None:
    a = parse_args(["--mode", "chat", "--permissions", "auto-safe", "--explain", "--max-cost", "0.5", "--workflow", "routing"])
    assert (a.mode, a.permissions, a.explain, a.max_cost, a.workflow) == ("chat", "auto-safe", True, 0.5, "routing")
    assert parse_args(["--yolo"]).yolo is True


def test_5_cli_new_flag_errors() -> None:
    with pytest.raises(ValueError, match="Invalid --mode: x"):
        parse_args(["--mode", "x"])
    with pytest.raises(ValueError, match="Invalid --permissions: nope"):
        parse_args(["--permissions", "nope"])
    with pytest.raises(ValueError, match="Invalid --max-cost: lots"):
        parse_args(["--max-cost", "lots"])
    with pytest.raises(ValueError, match="Missing value for --mode"):
        parse_args(["--mode"])
