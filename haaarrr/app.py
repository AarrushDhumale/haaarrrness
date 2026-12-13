"""app.py: assemble stages 5-11 into one ready-to-run agent.   [GIVEN glue]

Everything you built is a separate part. This file is the wiring diagram:

    mode ──► prompt + tools          (modes.py)
    level ─► permission gate          (permissions.py, safety.py)
    edits ─► checkpoints for /undo    (checkpoints.py)
    local? ► router + routed provider (routing.py)  ──► retries (providers/retry.py)
    skills ► use_skill tool + prompt  (skills.py)
    task ──► subagents                (agents/spawn.py)
    tracer ► every decision, visible  (trace.py)

Read it top to bottom once; then change one line and watch what changes.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from haaarrr.agent.loop import AgentOptions, PermissionGate
from haaarrr.agent.system_prompt import PromptEnv, build_system_prompt
from haaarrr.agents.spawn import SpawnState, SubagentRunner, TaskTool
from haaarrr.agents.tree import AgentTree
from haaarrr.budget import Budget
from haaarrr.checkpoints import CheckpointedTool
from haaarrr.modes import mode_prompt, tools_for_mode
from haaarrr.permissions import LeveledChecker, PermissionRule, PromptAnswer
from haaarrr.providers.provider import Provider
from haaarrr.providers.retry import RetryingProvider
from haaarrr.routing import Router, RoutedProvider
from haaarrr.skills import Skill, UseSkillTool, default_skill_dirs, load_skills, skills_prompt
from haaarrr.tools.extract import ExtractTool
from haaarrr.tools.index import default_registry
from haaarrr.tools.tool import ToolContext, ToolRegistry
from haaarrr.trace import Tracer
from haaarrr.types import ToolUseBlock
from haaarrr.ui.commands import SessionState
from collections.abc import Awaitable, Callable


class LiveGate:
    """Reads the level from SessionState on EVERY call, so /permissions takes effect immediately. [GIVEN]"""

    def __init__(self, inner: LeveledChecker, state: SessionState) -> None:
        self.inner, self.state = inner, state

    async def check(self, call: ToolUseBlock) -> bool:
        self.inner.level = self.state.level
        return await self.inner.check(call)


@dataclass
class Stack:
    options: AgentOptions
    state: SessionState
    tracer: Tracer
    tree: AgentTree
    budget: Budget
    router: Router | None = None
    routed: RoutedProvider | None = None
    skills: dict[str, Skill] = field(default_factory=dict)


def build_stack(
    *,
    cwd: str,
    provider: Provider,
    model: str,
    state: SessionState | None = None,
    local: tuple[Provider, str] | None = None,
    ask: Callable[[ToolUseBlock], Awaitable[PromptAnswer]] | None = None,
    rules: list[PermissionRule] | None = None,
    max_cost_usd: float | None = None,
    skill_dirs: list[Path] | None = None,
    project_instructions: str | None = None,
    tracer: Tracer | None = None,
) -> Stack:
    state = state or SessionState()
    tracer = tracer or Tracer()
    tree = AgentTree()
    ctx = ToolContext(cwd=cwd)

    # 1. Providers: retries around the API; optionally a local tier in front.
    remote: Provider = RetryingProvider(provider)
    router: Router | None = None
    routed: RoutedProvider | None = None
    active: Provider = remote
    if local is not None:
        router = Router(remote_model=model, local_model=local[1])
        routed = RoutedProvider(router, local[0], remote, tracer)
        active = routed
    tier_providers = {"local": (active, local[1]), "remote": (active, model)} if local else None

    # 2. Tools: defaults, with edits checkpointed so /undo works.
    registry = ToolRegistry()
    for name in default_registry().names():
        tool = default_registry().get(name)
        assert tool is not None
        registry.register(CheckpointedTool(tool, state.checkpoints) if name in ("write_file", "edit_file") else tool)
    state.skills = load_skills(skill_dirs if skill_dirs is not None else default_skill_dirs(cwd))
    registry.register(UseSkillTool(state.skills))
    registry.register(ExtractTool(active, local[1] if local else model))

    # 3. Permissions: rules, then the level, then the user.
    gate: PermissionGate = LiveGate(LeveledChecker(state.level, ctx, rules, ask), state)

    # 4. Subagents get the full registry (scoped per role); chat mode never sees `task`.
    options = AgentOptions(provider=active, model=model, system="", tools=registry, ctx=ctx, permissions=gate)
    if state.mode == "code":
        runner = SubagentRunner(options, tree, tracer, tier_providers)
        registry.register(TaskTool(runner, SpawnState()))
    options.tools = tools_for_mode(state.mode, registry)

    # Mode switches: call build_stack again with the same SessionState (cheap), so the tool list and prompt match.
    # 5. The system prompt names the tools and skills that survived the mode filter.
    env = PromptEnv(cwd, sys.platform, date.today().isoformat(), options.tools.names(), project_instructions, mode_prompt(state.mode))
    system = build_system_prompt(env)
    section = skills_prompt(state.skills, state.mode)
    options.system = system + ("\n\n" + section if section else "")
    return Stack(options, state, tracer, tree, Budget(max_cost_usd=max_cost_usd), router, routed, state.skills)

