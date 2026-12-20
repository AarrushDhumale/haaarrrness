from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from haaarrr.evals import (
    BUILTIN_TASKS,
    EvalTask,
    cli_eval_runner,
    format_eval_summary,
    run_eval,
    run_eval_task,
    task_by_id,
)
from tests.helpers import temp_dir


async def test_run_eval_task_and_trajectory_output() -> None:
    d = Path(temp_dir())

    async def runner(prompt: str, workspace: Path) -> dict[str, Any]:
        (workspace / "answer.txt").write_text("pebble", encoding="utf-8")
        return {
            "text": "PEBBLE",
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 12, "output_tokens": 3, "cost_usd": 0.001},
            "trajectory": [{"type": "event", "text": "hi"}, {"type": "message", "role": "user"}],
            "prompt_seen": prompt,
        }

    task = EvalTask(
        id="write_answer",
        prompt="write the codeword",
        files={"seed.txt": "seed"},
        verify=lambda ws, text: ((ws / "answer.txt").read_text() == "pebble" and "pebble" in text.lower(), "ok"),
    )
    result = await run_eval_task(task, runner, base_dir=d / "work", output_dir=d / "out")
    assert result.passed is True
    assert result.details == "ok"
    assert result.input_tokens == 12 and result.output_tokens == 3
    assert result.cost_usd == 0.001
    assert result.trajectory_path is not None
    lines = [json.loads(line) for line in Path(result.trajectory_path).read_text().splitlines()]
    assert lines[0]["type"] == "event"
    assert lines[-1]["type"] == "eval_result"
    assert lines[-1]["passed"] is True


async def test_eval_failure_error_and_summary() -> None:
    async def failing_runner(prompt: str, workspace: Path) -> dict[str, Any]:
        return {"text": "no", "error": "boom"}

    task = EvalTask(id="will_fail", prompt="x", verify=lambda ws, text: (False, "should not run"))
    result = await run_eval_task(task, failing_runner, base_dir=Path(temp_dir()))
    assert result.passed is False
    assert result.details == "boom"

    async def raising_runner(prompt: str, workspace: Path) -> dict[str, Any]:
        raise RuntimeError("runner crashed")

    result2 = await run_eval_task(task, raising_runner, base_dir=Path(temp_dir()))
    assert result2.passed is False
    assert "runner crashed" in result2.details
    summary = format_eval_summary([result, result2])
    assert "FAIL" in summary and "0/2 tasks passed" in summary


async def test_builtin_tasks_verify_correct_workspaces() -> None:
    d = Path(temp_dir())
    assert task_by_id("read_and_answer").id == "read_and_answer"
    assert len(BUILTIN_TASKS) >= 4

    async def runner(prompt: str, workspace: Path) -> dict[str, Any]:
        if prompt.startswith("Read notes.txt"):
            return {"text": "pebble"}
        if prompt.startswith("Create hello.py"):
            (workspace / "hello.py").write_text("print('hello')\n", encoding="utf-8")
            return {"text": "hello"}
        if prompt.startswith("Fix the bug"):
            (workspace / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            return {"text": "fixed"}
        if prompt.startswith("In README.md"):
            (workspace / "README.md").write_text("# Demo\n\nStatus: fixed\n", encoding="utf-8")
            return {"text": "done"}
        return {"text": ""}

    results = await run_eval(BUILTIN_TASKS[:4], runner, base_dir=d / "works")
    assert all(r.passed for r in results), [r.details for r in results]


def test_task_by_id_unknown_raises() -> None:
    try:
        task_by_id("does-not-exist")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError")


def test_cli_eval_runner_is_callable() -> None:
    runner = cli_eval_runner("model-x", ["--mode", "code"])
    assert callable(runner)
