"""spawn.py: when to start a subagent, and how to run one.   [YOU: 9.1, 9.2]

A subagent is `run_turn` with a FRESH history, a NARROWER tool set and its own
budget. It returns only its final text, so the parent's context stays small.
That is the whole value: context isolation and parallelism. It is NOT free:
every subagent re-reads what it needs and costs tokens, so for small tasks
it is pure overhead.

So spawning is a DECISION, and the decision (with its reason) is shown to the user.

COMPARE: Claude Code's Task tool; opencode's `task` tool and agent modes.
READ: Anthropic, "How we built our multi-agent research system".
"""

from __future__ import annotations

import asyncio
import dataclasses
from dataclasses import dataclass
from typing import Any

from haaarrr.agent.loop import AgentOptions, TurnResult, run_turn
from haaarrr.agents.tree import AgentTree
from haaarrr.providers.provider import Provider
from haaarrr.tools.tool import ToolContext, ToolError, ToolRegistry
from haaarrr.trace import Tracer
from haaarrr.types import Message, text_of

MAX_DEPTH = 2
MAX_CONCURRENT = 3
MIN_CHILD_BUDGET = 5_000
SMALL_TASK_CHARS = 200
MANY_FILES = 5

READ_ONLY_NAMES = ["read_file", "list_files", "grep"]
ROLES: dict[str, dict[str, Any]] = {
    "explorer": {
        "tools": READ_ONLY_NAMES,
        "tier": "local",
        "prompt": "You are an explorer subagent. Investigate with the read-only tools, then reply with a SHORT report of what you found (file paths and facts, no code dumps).",
    },
    "reviewer": {
        "tools": READ_ONLY_NAMES,
        "tier": "local",
        "prompt": "You are a reviewer subagent. Read the code you are pointed at and reply with a short list of concrete problems.",
    },
    "worker": {
        "tools": [*READ_ONLY_NAMES, "write_file", "edit_file", "bash"],
        "tier": "remote",
        "prompt": "You are a worker subagent. Complete exactly the task you are given, verify it, and reply with a short summary of what changed.",
    },
}


@dataclass
class SpawnState:
    depth: int = 0
    active_children: int = 0
    tokens_left: int = 100_000


@dataclass
class SpawnDecision:
    spawn: bool
    reason: str
    role: str = "explorer"
    tools: list[str] = dataclasses.field(default_factory=list)
    tier: str = "remote"


# TODO(9.1a): Decide whether to spawn. Return a SpawnDecision with a human-readable reason.
# HINT: Check IN THIS ORDER; the first rule that applies wins:
#   1. state.depth >= MAX_DEPTH                      -> no, "depth limit reached"
#   2. state.active_children >= MAX_CONCURRENT        -> no, "too many subagents already running"
#   3. state.tokens_left < MIN_CHILD_BUDGET           -> no, "not enough token budget left"
#   4. independent_parts >= 2                         -> yes, "{n} independent parts can run in parallel";
#                                                        role "worker" if needs_edit else "explorer"
#   5. est_files >= MANY_FILES                        -> yes, "reading {n} files would flood my context"; role "explorer"
#   6. otherwise                                      -> no, "small task: doing it directly is cheaper"
#      (task shorter than SMALL_TASK_CHARS is always rule 6 unless 4 or 5 applied)
# HINT: When spawn is True fill role, tools=list(ROLES[role]["tools"]), tier=ROLES[role]["tier"].
# TEST: pytest -k "9_1a"
def decide_spawn(
    task: str, state: SpawnState, est_files: int = 0, independent_parts: int = 1, needs_edit: bool = False
) -> SpawnDecision:
    if state.depth >= MAX_DEPTH:
        return SpawnDecision(False, "depth limit reached")
    if state.active_children >= MAX_CONCURRENT:
        return SpawnDecision(False, "too many subagents already running")
    if state.tokens_left < MIN_CHILD_BUDGET:
        return SpawnDecision(False, "not enough token budget left")
    if independent_parts >= 2:
        role = "worker" if needs_edit else "explorer"
        return SpawnDecision(
            True,
            f"{independent_parts} independent parts can run in parallel",
            role=role,
            tools=list(ROLES[role]["tools"]),
            tier=str(ROLES[role]["tier"]),
        )
    if est_files >= MANY_FILES:
        return SpawnDecision(
            True,
            f"reading {est_files} files would flood my context",
            role="explorer",
            tools=list(ROLES["explorer"]["tools"]),
            tier=str(ROLES["explorer"]["tier"]),
        )
    return SpawnDecision(False, "small task: doing it directly is cheaper")


# TODO(9.1b): A tool registry restricted to `names`.
# HINT: New ToolRegistry; for each name in names that exists in `parent`, register it.
#       NEVER include "task" (no subagents of subagents via the tool; depth is enforced separately).
# GOTCHA: a child must never get a tool its parent doesn't have. Skip names the parent lacks.
def scoped_registry(parent: ToolRegistry, names: list[str]) -> ToolRegistry:
    scoped = ToolRegistry()
    for name in names:
        if name == "task":
            continue
        tool = parent.get(name)
        if tool is not None:
            scoped.register(tool)
    return scoped


@dataclass
class SubagentRunner:
    parent: AgentOptions
    tree: AgentTree
    tracer: Tracer | None = None
    # Optional: a different provider/model per tier (stage 7). Fallback is the parent's.
    tier_providers: dict[str, tuple[Provider, str]] | None = None
    parent_node: int | None = None
    depth: int = 1
    # Writers must not run at the same time: two agents editing one tree will clash.
    write_lock: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)

    # TODO(9.2a): Run one subagent to completion and return its final text.
    # HINT: spec = ROLES[role]  (unknown role -> raise ToolError(f"Unknown role: {role}"))
    #       provider, model = self.tier_providers[spec["tier"]] if configured, else (parent.provider, parent.model).
    #       opts = dataclasses.replace(self.parent, provider=provider, model=model, system=spec["prompt"],
    #                tools=scoped_registry(self.parent.tools, spec["tools"]),
    #                ctx=ToolContext(cwd=self.parent.ctx.cwd, read_files=set(), signal=self.parent.ctx.signal),
    #                callbacks=None, max_iterations=20)
    #       (fresh read_files: the child has not read anything yet, so it must read before editing.)
    #       `permissions` stays the parent's gate: a child can never be more permissive than its parent.
    # HINT: node = self.tree.add(description, role, spec["tier"], self.parent_node);
    #       trace "spawn" f"{role}: {description}" if a tracer exists;
    #       history: list[Message] = []; result = await run_turn(history, prompt, opts).
    #       Update the node: status "done" (or "failed" if result.stop_reason == "error"), cost_usd = result.usage.cost_usd or 0.
    # HINT: Return the last assistant message's text (text_of(history[-1])) when stop_reason is end_turn / tool_use,
    #       else f"Subagent stopped: {result.stop_reason}" plus the error if there is one.
    # HINT: role "worker" must hold self.write_lock for the whole run: `async with self.write_lock:`.
    #       Readers (explorer, reviewer) must NOT take it, so they run in parallel.
    async def run(self, description: str, prompt: str, role: str) -> str:
        spec = ROLES.get(role)
        if spec is None:
            raise ToolError(f"Unknown role: {role}")
        tool_names = [str(name) for name in spec["tools"]]
        tier = str(spec["tier"])
        provider = self.parent.provider
        model = self.parent.model
        if self.tier_providers is not None and tier in self.tier_providers:
            provider, model = self.tier_providers[tier]
        else:
            tier = ""  # one model for everything: don't claim a local/remote split
        opts = dataclasses.replace(
            self.parent,
            provider=provider,
            model=model,
            system=str(spec["prompt"]),
            tools=scoped_registry(self.parent.tools, tool_names),
            ctx=ToolContext(
                cwd=self.parent.ctx.cwd,
                read_files=set(),
                signal=self.parent.ctx.signal,
                sandbox=self.parent.ctx.sandbox,
            ),
            callbacks=None,
            max_iterations=20,
        )
        node_id = self.tree.add(description, role, tier, self.parent_node, task=prompt)
        if self.tracer is not None:
            self.tracer.emit("spawn", f"{role}: {description}")

        history: list[Message] = []
        if role == "worker":
            async with self.write_lock:
                result: TurnResult = await run_turn(history, prompt, opts)
        else:
            result = await run_turn(history, prompt, opts)

        node = self.tree.get(node_id)
        node.status = "failed" if result.stop_reason == "error" else "done"
        node.cost_usd = result.usage.cost_usd or 0.0
        if result.stop_reason in ("end_turn", "tool_use"):
            return text_of(history[-1]) if history else ""
        message = f"Subagent stopped: {result.stop_reason}"
        if result.error:
            message += f": {result.error}"
        return message


class TaskTool:
    """The `task` tool the main agent calls to delegate. [shell GIVEN]"""

    name = "task"
    description = (
        "Delegate a self-contained job to a subagent with a fresh context. Roles: explorer (read-only search and "
        "reading), reviewer (read-only critique), worker (can edit files and run commands). The subagent returns a "
        "short report. Use it when a job reads many files or splits into independent parts; do small jobs yourself."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "description": {"type": "string", "description": "3-6 word title for the job"},
            "prompt": {"type": "string", "description": "Everything the subagent needs: it cannot see this conversation"},
            "role": {"type": "string", "enum": list(ROLES), "description": "explorer, reviewer or worker"},
        },
        "required": ["description", "prompt"],
    }
    read_only = False

    def __init__(self, runner: SubagentRunner, state: SpawnState | None = None) -> None:
        self.runner = runner
        self.state = state or SpawnState()

    # TODO(9.2b): Execute a delegation request.
    # HINT: role = input.get("role", "explorer"). decision = decide_spawn(input["prompt"], self.state,
    #       independent_parts=2, ...)? NO: the model already chose to delegate. Only enforce the HARD limits:
    #         state.depth >= MAX_DEPTH, active_children >= MAX_CONCURRENT, tokens_left < MIN_CHILD_BUDGET
    #       -> raise ToolError(f"Spawn refused: {reason}") using the same reason texts as decide_spawn.
    # HINT: Otherwise: self.state.active_children += 1; try: return await self.runner.run(...) ;
    #       finally: active_children -= 1. (try/finally so a crash can't leak a slot.)
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        role = str(input.get("role") or "explorer")
        description = str(input.get("description") or "")
        prompt = str(input.get("prompt") or "")
        if self.state.depth >= MAX_DEPTH:
            raise ToolError("Spawn refused: depth limit reached")
        if self.state.active_children >= MAX_CONCURRENT:
            raise ToolError("Spawn refused: too many subagents already running")
        if self.state.tokens_left < MIN_CHILD_BUDGET:
            raise ToolError("Spawn refused: not enough token budget left")
        self.state.active_children += 1
        try:
            return await self.runner.run(description, prompt, role)
        finally:
            self.state.active_children -= 1

