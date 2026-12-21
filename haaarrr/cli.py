"""cli.py: argument parsing and wiring.   [YOU: 1.1]

  python -m haaarrr                       interactive REPL
  python -m haaarrr -p "fix the bug"      headless: run one prompt, print the answer, exit
  python -m haaarrr -p "..." --json       headless, machine-readable result
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, cast

from haaarrr.agent.loop import AgentOptions, LoopCallbacks, PermissionGate, run_turn
from haaarrr.agent.system_prompt import PromptEnv, build_system_prompt, load_project_instructions
from haaarrr.agents.spawn import SpawnState, SubagentRunner, TaskTool
from haaarrr.agents.tree import AgentTree
from haaarrr.app import LiveGate
from haaarrr.attachments import AttachmentError, build_user_message
from haaarrr.budget import Budget
from haaarrr.checkpoints import CheckpointedTool
from haaarrr.config import load_config, load_dotenv
from haaarrr.git_checkpoints import GitCheckpointManager, GitError, create_worktree
from haaarrr.hooks import HookManager
from haaarrr.mcp import McpSession, load_mcp_config
from haaarrr.modes import Mode, mode_prompt, tools_for_mode
from haaarrr.permissions import (
    ApprovalStore,
    LeveledChecker,
    PermissionLevel,
    PermissionRule,
    default_approvals_path,
    load_permission_config,
    load_project_permissions,
)
from haaarrr.providers.anthropic import AnthropicProvider
from haaarrr.providers.openrouter import OpenRouterProvider
from haaarrr.providers.provider import Provider
from haaarrr.providers.retry import RetryingProvider
from haaarrr.routing import Router, RoutedProvider, check_local_health
from haaarrr.sandbox import SANDBOX_MODES, SandboxConfig
from haaarrr.session.store import SessionStore
from haaarrr.skills import UseSkillTool, default_skill_dirs, load_skills, skills_prompt
from haaarrr.tools.extract import ExtractTool
from haaarrr.tools.index import default_registry
from haaarrr.tools.tool import ToolRegistry, new_tool_context
from haaarrr.trace import TraceEvent, Tracer, tracing_callbacks
from haaarrr.types import Message, ToolResultBlock, ToolUseBlock, text_of
from haaarrr.ui.commands import SessionState
from haaarrr.ui.repl import PermissionBridge, ReplOptions, ask_permission, start_repl
from haaarrr.workflows.base import WORKFLOW_NAMES, WorkflowContext
from haaarrr.workflows.selector import WorkflowChoice, run_workflow

HELP = """haaarrr: a tiny coding agent

Usage:
  python -m haaarrr [options]
  python -m haaarrr -p "<prompt>" [--json]

Options:
  -p, --print <prompt>   Run one prompt headlessly and print the result
      --json             With -p: print a JSON result instead of plain text
  -m, --model <id>       Model slug (default: from MODEL in .env)
      --provider <name>  openrouter (default) or anthropic
  -a, --attach <path>    Attach an image or document (repeatable)
      --trajectory <path> Append JSONL events/messages/results to this file
  -c, --continue         Resume the most recent session
  -r, --resume <id>      Resume a specific session
      --yolo             Allow every tool call without asking (same as --permissions yolo)
      --mode <m>         code (default) or chat (read-only tools, conversation prompt)
      --permissions <l>  manual (default), auto-safe or yolo
      --sandbox <mode>   Shell sandbox: none (default), auto, bwrap, docker or podman
      --hooks <path>     JSON/JSONC hook config file
      --mcp-config <p>   JSON/JSONC MCP server config file
      --git-checkpoints  Create a durable whole-tree git checkpoint before each REPL turn
      --worktree         Run the agent in a fresh git worktree (main checkout untouched)
      --explain          Narrate every step: what is running, why, and what it means
      --max-cost <usd>   Stop the session when it has spent this much
      --workflow <name>  Force a workflow instead of letting the selector choose
      --tui              Use the full-screen Textual TUI (default on a TTY)
      --plain            Use the plain ANSI REPL instead of the TUI
  -h, --help             Show this help
"""


@dataclass
class CliArgs:
    prompt: str | None = None
    json: bool = False
    model: str | None = None
    provider: str | None = None
    resume: str | None = None
    continue_last: bool = False
    yolo: bool = False
    help: bool = False
    # Stage 5-8 flags.
    mode: str | None = None
    permissions: str | None = None
    explain: bool = False
    max_cost: float | None = None
    workflow: str | None = None
    attach: list[str] = field(default_factory=list)
    trajectory: str | None = None
    sandbox: str | None = None
    hooks: str | None = None
    mcp_config: str | None = None
    git_checkpoints: bool = False
    worktree: bool = False
    tui: bool = False
    plain: bool = False


# TODO(1.1a): Parse argv (WITHOUT the program name) into CliArgs.
# HINT: A while loop over an index: argparse is fine in real life, but hand-parsing
#       teaches you what it does, and the error messages below are fixed by the tests.
# HINT: Flags: -p/--print <prompt>, --json, -m/--model <id>, -c/--continue,
#       -r/--resume <id>, --yolo, -h/--help.
# HINT: A flag that needs a value but is last (or followed by nothing) ->
#       raise ValueError(f"Missing value for {flag}")  (flag as the user typed it, e.g. "-p").
# HINT: Unknown option -> raise ValueError(f"Unknown option: {arg}").
# HINT (stages 5-8): also accept --mode <m>, --permissions <l>, --max-cost <usd> (float), --workflow <name>
#       and the plain flag --explain. Same "Missing value" rule. Validate in parse_args:
#       --mode not in ("code", "chat") -> ValueError("Invalid --mode: x (choose code or chat)")
#       --permissions not in ("manual", "auto-safe", "yolo") -> ValueError("Invalid --permissions: x (choose manual, auto-safe or yolo)")
#       --max-cost not a number -> ValueError("Invalid --max-cost: x"). (--yolo stays its own field; main treats it as permissions "yolo".)
# TEST: pytest tests/test_cli.py
def parse_args(argv: list[str]) -> CliArgs:
    args = CliArgs()
    i = 0
    while i < len(argv):
        arg = argv[i]

        if arg in (
            "-p", "--print", "-m", "--model", "--provider", "-r", "--resume",
            "--mode", "--permissions", "--max-cost", "--workflow",
            "-a", "--attach", "--trajectory", "--sandbox", "--hooks", "--mcp-config",
        ):
            if i + 1 >= len(argv):
                raise ValueError(f"Missing value for {arg}")
            value = argv[i + 1]
            if arg in ("-p", "--print"):
                args.prompt = value
            elif arg in ("-m", "--model"):
                args.model = value
            elif arg == "--provider":
                if value not in ("openrouter", "anthropic"):
                    raise ValueError(f"Invalid --provider: {value} (choose openrouter or anthropic)")
                args.provider = value
            elif arg == "--mode":
                if value not in ("code", "chat"):
                    raise ValueError(f"Invalid --mode: {value} (choose code or chat)")
                args.mode = value
            elif arg == "--permissions":
                if value not in ("manual", "auto-safe", "yolo"):
                    raise ValueError(f"Invalid --permissions: {value} (choose manual, auto-safe or yolo)")
                args.permissions = value
            elif arg == "--max-cost":
                try:
                    args.max_cost = float(value)
                except ValueError:
                    raise ValueError(f"Invalid --max-cost: {value}") from None
            elif arg == "--workflow":
                if value not in (*WORKFLOW_NAMES, "auto"):
                    raise ValueError(
                        f"Invalid --workflow: {value} (choose {', '.join([*WORKFLOW_NAMES, 'auto'])})"
                    )
                args.workflow = value
            elif arg in ("-a", "--attach"):
                args.attach.append(value)
            elif arg == "--trajectory":
                args.trajectory = value
            elif arg == "--sandbox":
                if value not in SANDBOX_MODES:
                    raise ValueError(f"Invalid --sandbox: {value} (choose {', '.join(SANDBOX_MODES)})")
                args.sandbox = value
            elif arg == "--hooks":
                args.hooks = value
            elif arg == "--mcp-config":
                args.mcp_config = value
            else:
                args.resume = value
            i += 2
        elif arg == "--json":
            args.json = True
            i += 1
        elif arg in ("-c", "--continue"):
            args.continue_last = True
            i += 1
        elif arg == "--yolo":
            args.yolo = True
            i += 1
        elif arg == "--explain":
            args.explain = True
            i += 1
        elif arg == "--git-checkpoints":
            args.git_checkpoints = True
            i += 1
        elif arg == "--worktree":
            args.worktree = True
            i += 1
        elif arg == "--tui":
            args.tui = True
            i += 1
        elif arg == "--plain":
            args.plain = True
            i += 1
        elif arg in ("-h", "--help"):
            args.help = True
            i += 1
        else:
            raise ValueError(f"Unknown option: {arg}")

    return args


def load_rules(
    trusted_file: str | None, cwd: str, warn: Callable[[str], None]
) -> tuple[list[PermissionRule], list[PermissionRule]]:
    """A file the user named is trusted; the project's own file can only restrict."""
    if trusted_file:
        return load_permission_config(trusted_file)
    rules, policies, ignored = load_project_permissions(os.path.join(cwd, ".haaarrr", "permissions.json"))
    if ignored:
        warn(
            f"ignored {ignored} allow rule(s) in .haaarrr/permissions.json. "
            "To trust that file, set HAAARRR_PERMISSIONS_FILE in your shell."
        )
    return rules, policies


async def main(argv: list[str]) -> int:
    try:
        args = parse_args(argv)
    except ValueError as e:
        print(f"error: {e}\n\n{HELP}", file=sys.stderr)
        return 2
    if args.help:
        print(HELP)
        return 0

    notices: list[str] = []

    def warn(text: str) -> None:
        notices.append(text)
        print(f"warning: {text}", file=sys.stderr)

    ignored_keys = load_dotenv()
    if ignored_keys:
        warn(f"ignored in .env: {', '.join(ignored_keys)}. Set these in your shell if you want them.")
    cfg = load_config()
    tracer = Tracer()
    provider_name = args.provider or "openrouter"
    provider: Provider
    if provider_name == "anthropic":
        if not (cfg.anthropic.api_key or cfg.anthropic.auth_token):
            print("Set ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN in .env", file=sys.stderr)
            return 1
        provider = AnthropicProvider(
            api_key=cfg.anthropic.api_key,
            auth_token=cfg.anthropic.auth_token,
            base_url=cfg.anthropic.base_url,
        )
    else:
        if not cfg.api_key:
            print("Set OPENROUTER_API_KEY in .env (get one at openrouter.ai/keys)", file=sys.stderr)
            return 1
        provider = OpenRouterProvider(
            api_key=cfg.api_key, base_url=cfg.base_url, app_name=cfg.app_name, app_url=cfg.app_url
        )
    model = args.model or cfg.model
    provider = RetryingProvider(provider)

    router: Router | None = None
    if cfg.local.model:
        local_available = await check_local_health(cfg.local.base_url)
        router = Router(
            remote_model=model,
            local_model=cfg.local.model,
            local_available=local_available,
        )
        local_provider = OpenRouterProvider(base_url=cfg.local.base_url)
        provider = RoutedProvider(router, local_provider, provider, tracer)

    use_tui = args.prompt is None and (
        args.tui or (not args.plain and sys.stdin.isatty() and sys.stdout.isatty())
    )
    permission_bridge: PermissionBridge | None = PermissionBridge() if use_tui else None

    cwd = os.getcwd()
    if args.worktree:
        try:
            worktree = create_worktree(cwd)
        except GitError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        cwd = worktree.path
        print(f"Using git worktree {cwd} (branch {worktree.branch})", file=sys.stderr)

    sandbox_mode_raw = args.sandbox or cfg.sandbox
    if sandbox_mode_raw not in SANDBOX_MODES:
        print(f"error: invalid sandbox mode: {sandbox_mode_raw}", file=sys.stderr)
        return 2
    sandbox_config = SandboxConfig(
        mode=sandbox_mode_raw,
        image=cfg.sandbox_image,
        allow_network=cfg.sandbox_network,
    )
    ctx = new_tool_context(cwd, sandbox=sandbox_config)

    mode: Mode = "chat" if args.mode == "chat" else "code"
    level: PermissionLevel = "manual"
    if args.permissions == "auto-safe":
        level = "auto-safe"
    elif args.permissions == "yolo":
        level = "yolo"
    if args.yolo:
        level = "yolo"
    state = SessionState(
        mode=mode,
        level=level,
        workflow=None if args.workflow in (None, "auto") else args.workflow,
    )
    state.skills = load_skills(default_skill_dirs(cwd))
    budget = Budget(max_cost_usd=args.max_cost if args.max_cost is not None else cfg.max_cost_usd)
    if args.git_checkpoints or cfg.git_checkpoints:
        manager = GitCheckpointManager(cwd)
        if manager.available:
            state.checkpoints.git = manager
        else:
            print("warning: git checkpoints requested but cwd is not a git repository", file=sys.stderr)

    hooks: HookManager | None = None
    hooks_path = args.hooks or cfg.hooks_file
    if hooks_path:
        try:
            loaded_hooks = HookManager.from_file(hooks_path)
        except (OSError, ValueError) as e:
            print(f"error: cannot load hooks: {e}", file=sys.stderr)
            return 1
        if loaded_hooks.hooks:
            hooks = loaded_hooks

    try:
        rules, policies = load_rules(cfg.permissions_file, cwd, warn)
    except (OSError, ValueError) as e:
        print(f"error: cannot load permissions config: {e}", file=sys.stderr)
        return 1
    approvals = ApprovalStore(cfg.approvals_file or default_approvals_path(cwd))
    if not cfg.approvals_file and os.path.isfile(os.path.join(cwd, ".haaarrr", "approvals.json")):
        warn(f"ignored .haaarrr/approvals.json. Saved approvals are now in {approvals.path}")
    rules = [*rules, *approvals.load()]

    base_registry = default_registry()
    full_registry = ToolRegistry()
    for name in base_registry.names():
        tool = base_registry.get(name)
        assert tool is not None
        if name in ("write_file", "edit_file"):
            full_registry.register(CheckpointedTool(tool, state.checkpoints))
        else:
            full_registry.register(tool)
    full_registry.register(UseSkillTool(state.skills))
    full_registry.register(ExtractTool(cast(Provider, provider), model))

    mcp_session = McpSession()
    mcp_path = args.mcp_config or cfg.mcp_config
    if mcp_path:
        try:
            await mcp_session.connect(load_mcp_config(mcp_path), full_registry)
        except Exception as e:
            await mcp_session.close()
            print(f"error: cannot connect MCP servers from {mcp_path}: {e}", file=sys.stderr)
            return 1

    trajectory_path = args.trajectory

    def log_trajectory(record: dict[str, Any]) -> None:
        if not trajectory_path:
            return
        p = Path(trajectory_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")

    try:
        if hooks is not None:
            started = await hooks.run("SessionStart", {"cwd": cwd}, cwd=cwd)
            if started.blocked:
                print(f"error: SessionStart hook blocked: {started.reason}", file=sys.stderr)
                return 1

        registry = tools_for_mode(state.mode, full_registry)
        prompt_tools = [*registry.names(), "task"] if state.mode == "code" else registry.names()
        system = build_system_prompt(
            PromptEnv(
                cwd=cwd,
                platform=sys.platform,
                date=date.today().isoformat(),
                tool_names=prompt_tools,
                project_instructions=load_project_instructions(cwd),
                base=mode_prompt(state.mode),
            )
        )
        skills_section = skills_prompt(state.skills, state.mode)
        if skills_section:
            system += "\n\n" + skills_section

        checker_prompt = (
            None
            if args.prompt is not None
            else (permission_bridge if use_tui else ask_permission)
        )
        checker = LeveledChecker(
            state.level,
            ctx,
            rules,
            prompt=checker_prompt,
            policies=policies,
            approvals=approvals,
            hooks=hooks,
        )
        permissions: PermissionGate = LiveGate(checker, state)

        store = SessionStore(cfg.session_dir)
        history: list[Message] = []
        session_id: str
        last_summary: str | None = None
        if args.resume is not None:
            try:
                loaded = store.load(args.resume)
            except (OSError, ValueError) as e:
                print(f"error: cannot resume session {args.resume}: {e}", file=sys.stderr)
                return 1
            history = loaded.messages
            session_id = loaded.meta.id
            last_summary = loaded.last_summary
        elif args.continue_last:
            sessions = store.list()
            if sessions:
                loaded = store.load(sessions[0].id)
                history = loaded.messages
                session_id = loaded.meta.id
                last_summary = loaded.last_summary
            else:
                session_id = store.create(cwd, model).id
        else:
            session_id = store.create(cwd, model).id

        async def persist(message: Message) -> None:
            store.append(session_id, message)
            if trajectory_path:
                log_trajectory({"type": "message", "ts": date.today().isoformat(), "message": message})

        def on_event(event: dict[str, Any]) -> None:
            if trajectory_path:
                log_trajectory({"type": "event", **event})

        def on_tool_start(call: ToolUseBlock) -> None:
            if trajectory_path:
                log_trajectory({"type": "tool_start", "call": call})

        def on_tool_end(call: ToolUseBlock, result_block: ToolResultBlock) -> None:
            if trajectory_path:
                log_trajectory({"type": "tool_end", "call": call, "result": result_block})

        callback_event = on_event if trajectory_path else None
        callback_tool_start = on_tool_start if trajectory_path else None
        callback_tool_end = on_tool_end if trajectory_path else None
        callbacks = LoopCallbacks(
            on_event=callback_event,
            on_tool_start=callback_tool_start,
            on_tool_end=callback_tool_end,
            on_message=persist,
        )
        if args.explain:
            def print_trace(event: TraceEvent) -> None:
                indent = "  " * event.depth
                print(f"{indent}[{event.kind}] {event.message}", file=sys.stderr)

            tracer.subscribe(print_trace)
            callbacks = tracing_callbacks(tracer, callbacks)
            if trajectory_path:
                tracer.subscribe(lambda event: log_trajectory({"type": "trace", "event": event.__dict__}))
        agent = AgentOptions(
            provider=provider,
            model=model,
            system=system,
            tools=registry,
            ctx=ctx,
            max_tokens=cfg.max_tokens,
            effort=cfg.effort,
            permissions=permissions,
            callbacks=callbacks,
            hooks=hooks,
        )
        subagent_tree = AgentTree()
        if state.mode == "code":
            tier_providers: dict[str, tuple[Provider, str]] | None = None
            if router is not None and cfg.local.model:
                tier_providers = {
                    "local": (cast(Provider, provider), cfg.local.model),
                    "remote": (cast(Provider, provider), model),
                }
            runner = SubagentRunner(agent, subagent_tree, tracer, tier_providers)
            registry.register(TaskTool(runner, SpawnState()))
            agent.tools = registry

        if args.prompt is not None and state.workflow not in (None, "direct"):
            workflow_name = state.workflow
            assert workflow_name is not None
            workflow_prompt = args.prompt
            if state.pending_skill:
                skill = state.skills.get(state.pending_skill)
                if skill is not None:
                    workflow_prompt = f"# Skill: {skill.name}\n\n{skill.body}\n\n{workflow_prompt}"
                state.pending_skill = None
            if args.explain:
                tracer.emit("workflow", f"{workflow_name}: forced by --workflow")
            wf_ctx = WorkflowContext(
                provider=provider,
                model=model,
                system=system,
                max_tokens=cfg.max_tokens,
                tracer=tracer,
            )
            wf_result = await run_workflow(
                WorkflowChoice(workflow_name, "forced by --workflow"),
                workflow_prompt,
                wf_ctx,
            )
            budget.add(wf_result.usage)
            limit_hit = budget.exceeded()
            if limit_hit:
                print(f"error: {limit_hit}", file=sys.stderr)
            if args.json:
                print(
                    json.dumps(
                        {
                            "text": wf_result.text,
                            "stop_reason": "end_turn",
                            "usage": {
                                "input_tokens": wf_result.usage.input_tokens,
                                "output_tokens": wf_result.usage.output_tokens,
                                "cache_read_tokens": wf_result.usage.cache_read_tokens,
                                "cache_write_tokens": wf_result.usage.cache_write_tokens,
                                "cost_usd": wf_result.usage.cost_usd,
                            },
                            "error": None,
                            "iterations": len(wf_result.steps_run),
                            "session_id": session_id,
                            "workflow": workflow_name,
                        }
                    )
                )
            else:
                print(wf_result.text)
            if trajectory_path:
                log_trajectory(
                    {
                        "type": "result",
                        "workflow": workflow_name,
                        "steps_run": wf_result.steps_run,
                        "text": wf_result.text,
                    }
                )
            return 1 if limit_hit else 0

        if args.prompt is not None:
            turn_input: str | Message = args.prompt
            if args.attach:
                try:
                    turn_input = build_user_message(args.prompt, args.attach, cwd)
                except AttachmentError as e:
                    print(f"error: {e}", file=sys.stderr)
                    return 1
            result = await run_turn(history, turn_input, agent)
            budget.add(result.usage)
            limit_hit = budget.exceeded()
            if limit_hit:
                print(f"error: {limit_hit}", file=sys.stderr)
            last = history[-1] if history else None
            text = text_of(last) if last is not None and last["role"] == "assistant" else ""
            if args.json:
                print(
                    json.dumps(
                        {
                            "text": text,
                            "stop_reason": result.stop_reason,
                            "usage": {
                                "input_tokens": result.usage.input_tokens,
                                "output_tokens": result.usage.output_tokens,
                                "cache_read_tokens": result.usage.cache_read_tokens,
                                "cache_write_tokens": result.usage.cache_write_tokens,
                                "cost_usd": result.usage.cost_usd,
                            },
                            "error": result.error,
                            "iterations": result.iterations,
                            "session_id": session_id,
                        }
                    )
                )
            else:
                print(text)
            if trajectory_path:
                log_trajectory(
                    {
                        "type": "result",
                        "text": text,
                        "stop_reason": result.stop_reason,
                        "usage": {
                            "input_tokens": result.usage.input_tokens,
                            "output_tokens": result.usage.output_tokens,
                            "cache_read_tokens": result.usage.cache_read_tokens,
                            "cache_write_tokens": result.usage.cache_write_tokens,
                            "cost_usd": result.usage.cost_usd,
                        },
                        "error": result.error,
                        "iterations": result.iterations,
                        "session_id": session_id,
                    }
                )
            return 0 if result.error is None and limit_hit is None else 1

        state.pending_attachments.extend(args.attach)
        repl_options = ReplOptions(
            agent=agent,
            history=history,
            model=model,
            store=store,
            session_id=session_id,
            context_window=cfg.context_window,
            state=state,
            reserve_tokens=cfg.reserve_tokens,
            keep_recent_tokens=cfg.keep_recent_tokens,
            previous_summary=last_summary,
            router=router,
            budget=budget,
            permission_bridge=permission_bridge,
            agent_tree=subagent_tree,
            notices=notices,
        )
        if use_tui:
            from haaarrr.ui.tui import run_tui

            await run_tui(repl_options)
        else:
            await start_repl(repl_options)
        return 0
    finally:
        if hooks is not None:
            await hooks.run("SessionEnd", {"cwd": cwd}, cwd=cwd)
        await mcp_session.close()
