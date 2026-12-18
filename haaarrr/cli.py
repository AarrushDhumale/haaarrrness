"""cli.py: argument parsing and wiring.   [YOU: 1.1]

  python -m haaarrr                       interactive REPL
  python -m haaarrr -p "fix the bug"      headless: run one prompt, print the answer, exit
  python -m haaarrr -p "..." --json       headless, machine-readable result
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import date

from haaarrr.agent.loop import AgentOptions, LoopCallbacks, PermissionGate, run_turn
from haaarrr.agent.system_prompt import PromptEnv, build_system_prompt, load_project_instructions
from haaarrr.app import LiveGate
from haaarrr.checkpoints import CheckpointedTool
from haaarrr.config import load_config, load_dotenv
from haaarrr.modes import Mode, mode_prompt, tools_for_mode
from haaarrr.permissions import LeveledChecker, PermissionLevel
from haaarrr.providers.anthropic import AnthropicProvider
from haaarrr.providers.openrouter import OpenRouterProvider
from haaarrr.providers.provider import Provider
from haaarrr.session.store import SessionStore
from haaarrr.tools.index import default_registry
from haaarrr.tools.tool import ToolRegistry, new_tool_context
from haaarrr.types import Message, text_of
from haaarrr.ui.commands import SessionState
from haaarrr.ui.repl import ReplOptions, ask_permission, start_repl

HELP = """haaarrr: a tiny coding agent

Usage:
  python -m haaarrr [options]
  python -m haaarrr -p "<prompt>" [--json]

Options:
  -p, --print <prompt>   Run one prompt headlessly and print the result
      --json             With -p: print a JSON result instead of plain text
  -m, --model <id>       Model slug (default: from MODEL in .env)
      --provider <name>  openrouter (default) or anthropic
  -c, --continue         Resume the most recent session
  -r, --resume <id>      Resume a specific session
      --yolo             Allow every tool call without asking (same as --permissions yolo)
      --mode <m>         code (default) or chat (read-only tools, conversation prompt)
      --permissions <l>  manual (default), auto-safe or yolo
      --explain          Narrate every step: what is running, why, and what it means
      --max-cost <usd>   Stop the session when it has spent this much
      --workflow <name>  Force a workflow instead of letting the selector choose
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
                args.workflow = value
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
        elif arg in ("-h", "--help"):
            args.help = True
            i += 1
        else:
            raise ValueError(f"Unknown option: {arg}")

    return args


# TODO(1.1b): Wire everything together and return a process exit code.
# HINT: Steps:
#   1. args = parse_args(argv) (catch ValueError: print it + HELP to stderr, return 2).
#      args.help -> print HELP, return 0.
#   2. load_dotenv(); config = load_config(); --model overrides config.model.
#   3. No config.api_key -> print "Set OPENROUTER_API_KEY in .env (get one at openrouter.ai/keys)"
#      to stderr, return 1.
#   4. provider = OpenRouterProvider(api_key=..., base_url=..., app_name=..., app_url=...)
#      registry = default_registry(); ctx = new_tool_context(os.getcwd())
#   5. system = build_system_prompt(PromptEnv(cwd, sys.platform, date.today().isoformat(),
#                                             registry.names(), load_project_instructions(cwd)))
#   6. permissions: --yolo -> allow_all; else PermissionChecker(prompt=ask_permission) in REPL
#      mode, and PermissionChecker() (no prompt: asks are denied) in headless mode.
#   7. history: [] (or SessionStore(...).load(id).messages for --resume / -c).
#      Persist new messages via LoopCallbacks.on_message -> store.append (stage 4.1).
#   8. Headless (-p): run_turn once; print the final assistant text, or with --json
#      print json.dumps({"text", "stop_reason", "usage", "error"}). Return 0, or 1 on error.
#      Interactive: start_repl(...).
# HINT: Get the final text with text_of(history[-1]).
# GOTCHA: Print the answer to stdout and everything else (logs, errors) to stderr,
#         so `python -m haaarrr -p "..." | other-tool` works.
# STAGES 5-11: replace steps 4-6 with haaarrr.app.build_stack(...): it wires modes, permission levels,
#   checkpoints, routing, skills, subagents and tracing for you. See app.py and tests/test_app.py.
#   The REPL then calls handle_slash(line, stack.state) before sending a line to the model, and
#   print_flow / a Tracer subscriber to show decisions when --explain is set.
# NOTE: do steps 1-6 first and get "-p" working; add sessions (stage 4) and the REPL (1.6) later.
async def main(argv: list[str]) -> int:
    try:
        args = parse_args(argv)
    except ValueError as e:
        print(f"error: {e}\n\n{HELP}", file=sys.stderr)
        return 2
    if args.help:
        print(HELP)
        return 0

    load_dotenv()
    cfg = load_config()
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

    cwd = os.getcwd()
    ctx = new_tool_context(cwd)
    mode: Mode = "chat" if args.mode == "chat" else "code"
    level: PermissionLevel = "manual"
    if args.permissions == "auto-safe":
        level = "auto-safe"
    elif args.permissions == "yolo":
        level = "yolo"
    if args.yolo:
        level = "yolo"
    state = SessionState(mode=mode, level=level)

    base_registry = default_registry()
    full_registry = ToolRegistry()
    for name in base_registry.names():
        tool = base_registry.get(name)
        assert tool is not None
        if name in ("write_file", "edit_file"):
            full_registry.register(CheckpointedTool(tool, state.checkpoints))
        else:
            full_registry.register(tool)
    registry = tools_for_mode(state.mode, full_registry)
    system = build_system_prompt(
        PromptEnv(
            cwd=cwd,
            platform=sys.platform,
            date=date.today().isoformat(),
            tool_names=registry.names(),
            project_instructions=load_project_instructions(cwd),
            base=mode_prompt(state.mode),
        )
    )

    checker = LeveledChecker(
        state.level,
        ctx,
        prompt=None if args.prompt is not None else ask_permission,
    )
    permissions: PermissionGate = LiveGate(checker, state)

    store = SessionStore(cfg.session_dir)
    history: list[Message] = []
    session_id: str
    if args.resume is not None:
        try:
            loaded = store.load(args.resume)
        except (OSError, ValueError) as e:
            print(f"error: cannot resume session {args.resume}: {e}", file=sys.stderr)
            return 1
        history = loaded.messages
        session_id = loaded.meta.id
    elif args.continue_last:
        sessions = store.list()
        if sessions:
            loaded = store.load(sessions[0].id)
            history = loaded.messages
            session_id = loaded.meta.id
        else:
            session_id = store.create(cwd, model).id
    else:
        session_id = store.create(cwd, model).id

    async def persist(message: Message) -> None:
        store.append(session_id, message)

    agent = AgentOptions(
        provider=provider,
        model=model,
        system=system,
        tools=registry,
        ctx=ctx,
        max_tokens=cfg.max_tokens,
        effort=cfg.effort,
        permissions=permissions,
        callbacks=LoopCallbacks(on_message=persist),
    )

    if args.prompt is not None:
        result = await run_turn(history, args.prompt, agent)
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
                            "cost_usd": result.usage.cost_usd,
                        },
                        "error": result.error,
                    }
                )
            )
        else:
            print(text)
        return 0 if result.error is None else 1

    await start_repl(
        ReplOptions(
            agent=agent,
            history=history,
            model=model,
            store=store,
            session_id=session_id,
            context_window=cfg.context_window,
            state=state,
        )
    )
    return 0
