"""patterns.py: the five workflow patterns.   [YOU: 8.1]

Every function takes the task and a WorkflowContext and returns a
WorkflowResult. Use `ask(ctx, prompt, system=None, usage=usage)` from
base.py for each model call, pass the same `usage` object every time so
costs add up, and append a step name to `steps_run` after each call.

READ: anthropic.com/engineering/building-effective-agents (one section per pattern).
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter

from haaarrr.types import Usage
from haaarrr.workflows.base import WorkflowContext, WorkflowResult, ask

DEFAULT_CHAIN = ["Write a first draft answering the task.", "Improve the draft: fix errors and tighten the wording."]


# TODO(8.1a): Prompt chain: each stage sees the previous stage's output.
# HINT: result = ""; for i, instruction in enumerate(stages):
#         prompt = f"Task:\n{task}\n\n{instruction}" for i == 0, else
#         f"Task:\n{task}\n\nPrevious output:\n{result}\n\n{instruction}"
#         result = await ask(...); steps_run.append(f"stage {i + 1}")
# HINT: return WorkflowResult(result, steps_run, usage). One model call per stage, in order.
# GOTCHA: a "gate" between stages (check the output before continuing) is the other half of this pattern.
#         Not needed here, but notice where you'd put it.
async def prompt_chain(task: str, ctx: WorkflowContext, stages: list[str] | None = None) -> WorkflowResult:
    usage = Usage()
    steps_run: list[str] = []
    result = ""
    for index, instruction in enumerate(stages if stages is not None else DEFAULT_CHAIN):
        if index == 0:
            prompt = f"Task:\n{task}\n\n{instruction}"
        else:
            prompt = f"Task:\n{task}\n\nPrevious output:\n{result}\n\n{instruction}"
        result = await ask(ctx, prompt, usage=usage)
        steps_run.append(f"stage {index + 1}")
    return WorkflowResult(result, steps_run, usage)


def _add_usage(target: Usage, extra: Usage) -> None:
    target.input_tokens += extra.input_tokens
    target.output_tokens += extra.output_tokens
    if extra.cache_read_tokens is not None:
        target.cache_read_tokens = (target.cache_read_tokens or 0) + extra.cache_read_tokens
    if extra.cache_write_tokens is not None:
        target.cache_write_tokens = (target.cache_write_tokens or 0) + extra.cache_write_tokens
    if extra.cost_usd is not None:
        target.cost_usd = (target.cost_usd or 0) + extra.cost_usd


# TODO(8.1b): Routing: classify, then answer with the matching specialised prompt.
# HINT: handlers maps a label to the system prompt for that kind of input, and MUST contain "default".
#       1. label = (await ask(ctx, f"Classify the task as one of: {', '.join(handlers)}.\nReply with only the label.\n\nTask: {task}")).strip().lower()
#       2. label not in handlers -> use "default".
#       3. answer = await ask(ctx, task, system=handlers[label]).
# HINT: steps_run = ["classify", f"handle:{label}"]. Two model calls total.
async def route_workflow(task: str, ctx: WorkflowContext, handlers: dict[str, str]) -> WorkflowResult:
    usage = Usage()
    labels = ", ".join(handlers)
    raw = await ask(
        ctx,
        f"Classify the task as one of: {labels}.\nReply with only the label.\n\nTask: {task}",
        usage=usage,
    )
    label = raw.strip().lower()
    if label not in handlers:
        label = "default"
    answer = await ask(ctx, task, system=handlers.get(label, ctx.system), usage=usage)
    return WorkflowResult(answer, ["classify", f"handle:{label}"], usage)


# TODO(8.1c): Parallelization: sectioning. Run independent subtasks at the same time.
# HINT: await asyncio.gather(*(ask(ctx, s, usage=usage) for s in subtasks)). gather keeps input order.
# HINT: combined text = the answers joined with "\n\n", in subtask order. steps_run = ["parallel x{len(subtasks)}"].
# HINT: no subtasks -> WorkflowResult("", [], usage) without calling the model.
async def parallel_sections(subtasks: list[str], ctx: WorkflowContext) -> WorkflowResult:
    usage = Usage()
    if not subtasks:
        return WorkflowResult("", [], usage)
    answers = list(await asyncio.gather(*(ask(ctx, subtask, usage=usage) for subtask in subtasks)))
    return WorkflowResult("\n\n".join(answers), [f"parallel x{len(subtasks)}"], usage)


# TODO(8.1d): Parallelization: voting. Ask the SAME question n times and take the most common answer.
# HINT: answers = await gather of n identical asks; normalise with .strip().lower() to compare;
#       Counter(...).most_common(1). Return the ORIGINAL (un-lowered) text of the first answer that matches the winner.
# HINT: steps_run = [f"vote x{n}"]. Ties: Counter keeps first-seen order, so the earliest wins.
async def vote(task: str, ctx: WorkflowContext, n: int = 3) -> WorkflowResult:
    usage = Usage()
    if n <= 0:
        return WorkflowResult("", [], usage)
    answers = list(await asyncio.gather(*(ask(ctx, task, usage=usage) for _ in range(n))))
    normalized = [answer.strip().lower() for answer in answers]
    winner = Counter(normalized).most_common(1)[0][0]
    chosen = next((answer for answer, norm in zip(answers, normalized) if norm == winner), answers[0])
    return WorkflowResult(chosen, [f"vote x{n}"], usage)


# TODO(8.1e): Orchestrator-workers: a planner invents the subtasks at runtime.
# HINT: 1. plan = await ask(ctx, f"Split this task into 2-5 independent subtasks. Reply with ONLY a JSON array of strings.\n\nTask: {task}")
#       2. parse: find the first [...] in the reply with re.search(r"\[.*\]", plan, re.DOTALL), json.loads it.
#          On any failure, or if it is not a non-empty list of strings: subtasks = [task].
#       3. workers = await parallel_sections(subtasks, ctx)  (workers' usage must be added to yours)
#       4. final = await ask(ctx, f"Task: {task}\n\nSubtask results:\n{workers.text}\n\nCombine these into one answer.")
# HINT: steps_run = ["plan", f"workers x{len(subtasks)}", "synthesize"].
# GOTCHA: models love wrapping JSON in prose or ``` fences. That is why step 2 searches instead of parsing the whole reply.
async def orchestrate(task: str, ctx: WorkflowContext) -> WorkflowResult:
    usage = Usage()
    steps_run: list[str] = []
    plan = await ask(
        ctx,
        f"Split this task into 2-5 independent subtasks. Reply with ONLY a JSON array of strings.\n\nTask: {task}",
        usage=usage,
    )
    steps_run.append("plan")
    subtasks = [task]
    try:
        match = re.search(r"\[.*\]", plan, re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, list) and parsed and all(isinstance(item, str) for item in parsed):
                subtasks = parsed
    except (ValueError, TypeError):
        subtasks = [task]
    workers = await parallel_sections(subtasks, ctx)
    _add_usage(usage, workers.usage)
    steps_run.append(f"workers x{len(subtasks)}")
    final = await ask(
        ctx,
        f"Task: {task}\n\nSubtask results:\n{workers.text}\n\nCombine these into one answer.",
        usage=usage,
    )
    steps_run.append("synthesize")
    return WorkflowResult(final, steps_run, usage)


# TODO(8.1f): Evaluator-optimizer: generate, critique, revise.
# HINT: draft = await ask(ctx, task).
#       repeat up to max_rounds:
#         verdict = await ask(ctx, f"Task: {task}\n\nAnswer:\n{draft}\n\nIf the answer is good, reply exactly PASS. Otherwise list what to fix.")
#         verdict.strip().upper().startswith("PASS") -> stop.
#         else draft = await ask(ctx, f"Task: {task}\n\nAnswer:\n{draft}\n\nFeedback:\n{verdict}\n\nWrite an improved answer.")
# HINT: steps_run: "generate", then "evaluate" / "revise" pairs as they happen (a PASS adds only "evaluate").
# GOTCHA: ALWAYS cap the rounds. A critic that is never satisfied is an infinite money loop.
async def evaluate_optimize(task: str, ctx: WorkflowContext, max_rounds: int = 3) -> WorkflowResult:
    usage = Usage()
    steps_run = ["generate"]
    draft = await ask(ctx, task, usage=usage)
    for _ in range(max(0, max_rounds)):
        verdict = await ask(
            ctx,
            f"Task: {task}\n\nAnswer:\n{draft}\n\n"
            "If the answer is good, reply exactly PASS. Otherwise list what to fix.",
            usage=usage,
        )
        steps_run.append("evaluate")
        if verdict.strip().upper().startswith("PASS"):
            break
        draft = await ask(
            ctx,
            f"Task: {task}\n\nAnswer:\n{draft}\n\nFeedback:\n{verdict}\n\nWrite an improved answer.",
            usage=usage,
        )
        steps_run.append("revise")
    return WorkflowResult(draft, steps_run, usage)


async def direct(task: str, ctx: WorkflowContext) -> WorkflowResult:
    """No workflow: a single model call. (The real 'direct' path runs the agent loop; see selector.run_workflow.) [GIVEN]"""
    usage = Usage()
    text = await ask(ctx, task, usage=usage)
    return WorkflowResult(text, ["answer"], usage)
