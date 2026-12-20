"""selector.py: pick a workflow for a task, cheaply.   [YOU: 8.2]

A small, cheap model (local if you have one) reads the task and answers with
JSON. We never trust it blindly: the answer is validated, and anything odd
falls back to heuristics and finally to `direct`.

Rule of thumb from "Building effective agents": use the SIMPLEST pattern
that works. Most tasks are `direct`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from haaarrr.providers.provider import Provider
from haaarrr.types import Usage
from haaarrr.workflows.base import WORKFLOW_NAMES, WorkflowContext, WorkflowResult, ask
from haaarrr.workflows import patterns


@dataclass
class WorkflowChoice:
    name: str
    reason: str
    params: dict[str, Any] = field(default_factory=dict)


SELECTOR_PROMPT = """Choose the simplest workflow for the task.
Workflows: {names}.
- direct: a single question or ordinary coding task (default)
- prompt_chain: a task with clear sequential stages (outline, then write, then polish)
- routing: inputs of several kinds that each need different handling
- parallelization: several independent parts, or one answer worth cross-checking
- orchestrator_workers: a big task whose subtasks are not known in advance
- evaluator_optimizer: quality matters and there is a clear way to judge it
Reply with ONLY JSON: {{"workflow": "...", "reason": "one sentence"}}

Task: {task}"""


# TODO(8.2a): Parse and VALIDATE the selector model's reply.
# HINT: find the first {...} with re.search(r"\{.*\}", raw, re.DOTALL); json.loads it (catch ValueError).
# HINT: must be a dict whose "workflow" is a string in WORKFLOW_NAMES. Otherwise return None.
# HINT: reason = data.get("reason") if it is a str else "". params = data.get("params") if it is a dict else {}.
def parse_choice(raw: str) -> WorkflowChoice | None:
    try:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return None
        data: Any = json.loads(match.group(0))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    name = data.get("workflow")
    if not isinstance(name, str) or name not in WORKFLOW_NAMES:
        return None
    reason_raw = data.get("reason")
    reason: str = reason_raw if isinstance(reason_raw, str) else ""
    params_raw = data.get("params")
    params: dict[str, Any] = params_raw if isinstance(params_raw, dict) else {}
    return WorkflowChoice(name=name, reason=reason, params=params)


# TODO(8.2b): Rules that work with no model at all (offline, or the selector failed).
# HINT: lowercase the task. First match wins, in this order:
#   "until" / "polish" / "refine" / "make sure it's good"   -> evaluator_optimizer
#   "in parallel" / "compare" / "each of" / "cross-check"   -> parallelization
#   "multiple files" / "across the codebase" / "big project" -> orchestrator_workers
#   "step by step" / "outline then" / "first ... then"       -> prompt_chain
#       (simplest: "step by step" in t or "outline" in t or ("first" in t and "then" in t))
#   otherwise -> direct
# HINT: reason should say which rule fired, e.g. "heuristic: mentions 'compare'".
def heuristic_choice(task: str) -> WorkflowChoice:
    lowered = task.lower()
    for keyword in ("until", "polish", "refine", "make sure it's good"):
        if keyword in lowered:
            return WorkflowChoice(
                "evaluator_optimizer",
                f"heuristic: mentions '{keyword}'",
            )
    for keyword in ("in parallel", "compare", "each of", "cross-check"):
        if keyword in lowered:
            return WorkflowChoice("parallelization", f"heuristic: mentions '{keyword}'")
    for keyword in ("multiple files", "across the codebase", "big project"):
        if keyword in lowered:
            return WorkflowChoice(
                "orchestrator_workers",
                f"heuristic: mentions '{keyword}'",
            )
    if "step by step" in lowered or "outline" in lowered or ("first" in lowered and "then" in lowered):
        return WorkflowChoice(
            "prompt_chain",
            "heuristic: sequential or step-by-step wording",
        )
    return WorkflowChoice("direct", "heuristic: default to the simplest direct workflow")


# TODO(8.2c): Choose a workflow: model first, then heuristics.
# HINT: raw = await ask(ctx, SELECTOR_PROMPT.format(names=", ".join(WORKFLOW_NAMES), task=task), usage=usage)
#       choice = parse_choice(raw). If ask raises ANY Exception, or parse_choice gives None -> heuristic_choice(task).
# HINT: Emit a trace event with ctx.tracer if there is one: kind "workflow", message
#       f"{choice.name}: {choice.reason}".
# GOTCHA: the selector costs a model call on EVERY task. Use the cheapest model for ctx (stage 7 routes it local).
async def select_workflow(task: str, ctx: WorkflowContext) -> WorkflowChoice:
    usage = Usage()
    choice: WorkflowChoice | None = None
    try:
        raw = await ask(
            ctx,
            SELECTOR_PROMPT.format(names=", ".join(WORKFLOW_NAMES), task=task),
            usage=usage,
        )
        choice = parse_choice(raw)
    except Exception:
        choice = None
    if choice is None:
        choice = heuristic_choice(task)
    if ctx.tracer is not None:
        ctx.tracer.emit("workflow", f"{choice.name}: {choice.reason}")
    return choice


async def run_workflow(choice: WorkflowChoice, task: str, ctx: WorkflowContext) -> WorkflowResult:
    """Dispatch a choice to its pattern. `direct` here is one call: the REPL runs the agent loop instead. [GIVEN]"""
    n = choice.name
    if n == "prompt_chain":
        return await patterns.prompt_chain(task, ctx)
    if n == "routing":
        handlers = choice.params.get("handlers") or {"default": ctx.system}
        return await patterns.route_workflow(task, ctx, dict(handlers))
    if n == "parallelization":
        subtasks = choice.params.get("subtasks")
        if isinstance(subtasks, list) and subtasks:
            return await patterns.parallel_sections([str(s) for s in subtasks], ctx)
        return await patterns.vote(task, ctx)
    if n == "orchestrator_workers":
        return await patterns.orchestrate(task, ctx)
    if n == "evaluator_optimizer":
        return await patterns.evaluate_optimize(task, ctx)
    return await patterns.direct(task, ctx)

