"""cli.py: argument parsing and wiring.   [YOU: 1.1]

  python -m haaarrr                       interactive REPL
  python -m haaarrr -p "fix the bug"      headless: run one prompt, print the answer, exit
  python -m haaarrr -p "..." --json       headless, machine-readable result
"""

from __future__ import annotations

from dataclasses import dataclass

HELP = """haaarrr: a tiny coding agent

Usage:
  python -m haaarrr [options]
  python -m haaarrr -p "<prompt>" [--json]

Options:
  -p, --print <prompt>   Run one prompt headlessly and print the result
      --json             With -p: print a JSON result instead of plain text
  -m, --model <id>       Model slug (default: from MODEL in .env)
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
    raise NotImplementedError("TODO(1.1a): parse_args")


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
    raise NotImplementedError("TODO(1.1b): main")
