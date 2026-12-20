"""evals.py: small offline-friendly evaluation harness and trajectory logging.

Runs a set of coding-agent tasks in isolated temp workspaces, records pass/fail,
token/cost usage, timing, and a trajectory file per task. Either pass an async
runner function (used in tests) or use the built-in CLI runner, which invokes
`python -m haaarrr -p ... --json --trajectory ...` in each workspace.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class EvalTask:
    id: str
    prompt: str
    files: dict[str, str] = field(default_factory=dict)
    verify: Callable[[Path, str], tuple[bool, str]] = field(
        default_factory=lambda: (lambda workspace, text: (True, "ok"))
    )
    yolo: bool = True


@dataclass
class EvalTaskResult:
    task_id: str
    passed: bool
    details: str
    text: str = ""
    error: str | None = None
    stop_reason: str | None = None
    duration_s: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    trajectory_path: str | None = None
    workspace: str | None = None


EvalRunner = Callable[[str, Path], Awaitable[dict[str, Any]]]


def _verify_read_codeword(workspace: Path, text: str) -> tuple[bool, str]:
    ok = "pebble" in text.lower()
    return ok, "codeword present" if ok else "codeword missing"


def _verify_created_script(workspace: Path, text: str) -> tuple[bool, str]:
    script = workspace / "hello.py"
    if not script.is_file():
        return False, "hello.py not created"
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=False)
    ok = result.returncode == 0 and "hello" in result.stdout.lower()
    return ok, f"stdout={result.stdout.strip()!r}"


def _verify_fix_bug(workspace: Path, text: str) -> tuple[bool, str]:
    result = subprocess.run(
        [sys.executable, "-c", "import calc; assert calc.add(2, 3) == 5"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    ok = result.returncode == 0
    return ok, "add(2,3)==5" if ok else (result.stderr.strip() or "add() still wrong")


def _verify_edit_readme(workspace: Path, text: str) -> tuple[bool, str]:
    readme = workspace / "README.md"
    if not readme.is_file():
        return False, "README.md missing"
    content = readme.read_text(encoding="utf-8")
    ok = "Status: fixed" in content and "Status: broken" not in content
    return ok, "readme updated" if ok else "readme not updated"


BUILTIN_TASKS: list[EvalTask] = [
    EvalTask(
        id="read_and_answer",
        prompt="Read notes.txt and reply with only the codeword it contains.",
        files={"notes.txt": "Project codeword: PEBBLE\n"},
        verify=_verify_read_codeword,
    ),
    EvalTask(
        id="create_script",
        prompt="Create hello.py that prints hello when run, run it with python, and reply with the output.",
        verify=_verify_created_script,
    ),
    EvalTask(
        id="fix_bug",
        prompt="Fix the bug in calc.py so that add(2, 3) returns 5. Edit the file instead of only explaining.",
        files={"calc.py": "def add(a, b):\n    return a - b\n"},
        verify=_verify_fix_bug,
    ),
    EvalTask(
        id="edit_readme",
        prompt="In README.md replace 'Status: broken' with 'Status: fixed' and reply done.",
        files={"README.md": "# Demo\n\nStatus: broken\n"},
        verify=_verify_edit_readme,
    ),
]


def task_by_id(task_id: str, tasks: list[EvalTask] | None = None) -> EvalTask:
    for task in tasks if tasks is not None else BUILTIN_TASKS:
        if task.id == task_id:
            return task
    raise KeyError(f"Unknown eval task: {task_id}")


async def run_eval_task(
    task: EvalTask,
    runner: EvalRunner,
    *,
    base_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> EvalTaskResult:
    root = Path(base_dir) if base_dir is not None else Path(tempfile.mkdtemp(prefix="haaarrr-eval-"))
    workspace = root / f"{task.id}-{uuid.uuid4().hex[:6]}"
    workspace.mkdir(parents=True, exist_ok=True)
    for rel, content in task.files.items():
        path = workspace / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    t0 = time.monotonic()
    raw: dict[str, Any]
    try:
        raw = await runner(task.prompt, workspace)
    except Exception as e:  # noqa: BLE001 - eval failures are data
        raw = {"text": "", "error": f"runner raised: {e}"}
    duration = time.monotonic() - t0

    text = str(raw.get("text") or "")
    error_value = raw.get("error")
    error = str(error_value) if error_value is not None else None
    usage_value = raw.get("usage")
    usage: dict[str, Any] = usage_value if isinstance(usage_value, dict) else {}
    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    cost_raw = usage.get("cost_usd")
    cost = float(cost_raw) if isinstance(cost_raw, (int, float)) else None

    if error is not None:
        passed, details = False, error
    else:
        try:
            passed, details = task.verify(workspace, text)
        except Exception as e:  # noqa: BLE001
            passed, details = False, f"verifier raised: {e}"

    trajectory_path: str | None = None
    if output_dir is not None:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        trajectory_path = str(out_dir / f"{task.id}-{uuid.uuid4().hex[:6]}.jsonl")
        with open(trajectory_path, "w", encoding="utf-8") as f:
            for record in raw.get("trajectory", []) if isinstance(raw.get("trajectory"), list) else []:
                f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
            f.write(
                json.dumps(
                    {
                        "type": "eval_result",
                        "task_id": task.id,
                        "passed": passed,
                        "details": details,
                        "text": text,
                        "error": error,
                        "stop_reason": raw.get("stop_reason"),
                        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens, "cost_usd": cost},
                        "duration_s": duration,
                    },
                    default=str,
                    ensure_ascii=False,
                )
                + "\n"
            )

    return EvalTaskResult(
        task_id=task.id,
        passed=passed,
        details=details,
        text=text,
        error=error,
        stop_reason=str(raw["stop_reason"]) if raw.get("stop_reason") is not None else None,
        duration_s=duration,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        trajectory_path=trajectory_path,
        workspace=str(workspace),
    )


async def run_eval(
    tasks: list[EvalTask],
    runner: EvalRunner,
    *,
    base_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> list[EvalTaskResult]:
    results: list[EvalTaskResult] = []
    for task in tasks:
        results.append(await run_eval_task(task, runner, base_dir=base_dir, output_dir=output_dir))
    return results


def format_eval_summary(results: list[EvalTaskResult]) -> str:
    lines = ["task                  result  in_tok  out_tok  cost_usd  duration  details"]
    for r in results:
        cost = f"${r.cost_usd:.4f}" if r.cost_usd is not None else "-"
        lines.append(
            f"{r.task_id:<21} {'PASS' if r.passed else 'FAIL':<6}  {r.input_tokens:>6}  "
            f"{r.output_tokens:>7}  {cost:<8}  {r.duration_s:>7.2f}s  {r.details}"
        )
    passed = sum(1 for r in results if r.passed)
    lines.append(f"\n{passed}/{len(results)} tasks passed")
    return "\n".join(lines)


def cli_eval_runner(model: str | None = None, extra_args: list[str] | None = None) -> EvalRunner:
    """Build a runner that invokes this CLI in a subprocess with --json and a trajectory log."""

    async def run(prompt: str, workspace: Path) -> dict[str, Any]:
        traj = workspace / ".haaarrr-trajectory.jsonl"
        sessions = workspace / ".haaarrr-eval-sessions"
        env = os.environ.copy()
        env["HAAARRR_SESSION_DIR"] = str(sessions)
        cmd = [sys.executable, "-m", "haaarrr", "--yolo", "--json", "--trajectory", str(traj)]
        if model:
            cmd += ["-m", model]
        if extra_args:
            cmd += extra_args
        cmd += ["-p", prompt]
        proc = await asyncio.to_thread(
            subprocess.run,
            cmd,
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            data: dict[str, Any] = json.loads(proc.stdout.strip() or "{}")
        except json.JSONDecodeError:
            data = {"text": proc.stdout, "error": proc.stderr.strip() or f"exit {proc.returncode}"}
        records: list[dict[str, Any]] = []
        if traj.is_file():
            for line in traj.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(parsed, dict):
                        records.append(parsed)
        data["trajectory"] = records
        return data

    return run


async def _main_async(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run haaarrr evaluation tasks")
    parser.add_argument("--model", default=None, help="Model slug passed to the CLI runner")
    parser.add_argument("--output", default="eval-runs", help="Directory for trajectories and results.json")
    parser.add_argument("--tasks", default="", help="Comma-separated task IDs (default: all built-in tasks)")
    parser.add_argument("--keep-workspaces", action="store_true", help="Keep temp task workspaces under --output")
    args = parser.parse_args(argv)

    selected = BUILTIN_TASKS
    if args.tasks.strip():
        selected = [task_by_id(name.strip()) for name in args.tasks.split(",") if name.strip()]

    # The subprocess runs inside each temp workspace, so pass keys from our cwd .env via env.
    from haaarrr.config import load_dotenv

    load_dotenv()
    out_dir = Path(args.output)
    base_dir = out_dir / "workspaces" if args.keep_workspaces else None
    results = await run_eval(
        selected,
        cli_eval_runner(args.model),
        base_dir=base_dir,
        output_dir=out_dir / "trajectories",
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = [r.__dict__ for r in results]
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(format_eval_summary(results))
    if not args.keep_workspaces:
        for r in results:
            if r.workspace:
                shutil.rmtree(r.workspace, ignore_errors=True)
    return 0 if all(r.passed for r in results) else 1


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_main_async(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
