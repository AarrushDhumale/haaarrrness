# Configuration and usage

This document collects the runtime knobs added across the project. Defaults live in `haaarrr/config.py`; `.env` is loaded automatically from the current directory without overriding existing environment variables.

## Environment (`.env`)

```env
# Required for OpenRouter
OPENROUTER_API_KEY=sk-or-v1-...

# Model default (any OpenRouter slug; use cheap ones for testing)
HAAARRR_MODEL=deepseek/deepseek-v4.1-flash
# Other useful examples:
# anthropic/claude-haiku-5.5
# anthropic/claude-sonnet-5.5

# Optional request/runtime settings
HAAARRR_EFFORT=medium
HAAARRR_MAX_TOKENS=16000
HAAARRR_MAX_COST=1.00
HAAARRR_CONTEXT_WINDOW=200000
HAAARRR_RESERVE_TOKENS=16384
HAAARRR_KEEP_RECENT_TOKENS=20000
HAAARRR_SESSION_DIR=~/.haaarrr/sessions
HAAARRR_APP_URL=https://github.com/<you>/haaarrr
HAAARRR_APP_NAME=haaarrr
OPENROUTER_BASE_URL=http://localhost:11434/v1

# Native Anthropic adapter (use --provider anthropic)
ANTHROPIC_API_KEY=
# or OpenRouter Messages endpoint:
# ANTHROPIC_AUTH_TOKEN=<openrouter-key>
# ANTHROPIC_BASE_URL=https://openrouter.ai/api

# Local Ollama-compatible tier routing
# HAAARRR_LOCAL_BASE_URL=http://localhost:11434/v1
# HAAARRR_LOCAL_MODEL=qwen2.5-coder:7b

# Optional shell sandbox: none | auto | bwrap | docker | podman
# HAAARRR_SANDBOX=none
# HAAARRR_SANDBOX_IMAGE=bash:5
# HAAARRR_SANDBOX_NETWORK=false

# Persistent config file overrides
# HAAARRR_PERMISSIONS_FILE=.haaarrr/permissions.json
# HAAARRR_APPROVALS_FILE=.haaarrr/approvals.json
# HAAARRR_HOOKS_FILE=.haaarrr/hooks.json
# HAAARRR_MCP_CONFIG=.haaarrr/mcp.json
# HAAARRR_GIT_CHECKPOINTS=false
```

## CLI flags

Run `python -m haaarrr --help` for the live list.

```text
-p, --print <prompt>   headless one-shot run
    --json             machine-readable JSON output with -p
-m, --model <id>       model slug override
    --provider <name>  openrouter (default) or anthropic
-a, --attach <path>    attach image/document to prompt (repeatable)
    --trajectory <path> append JSONL events/messages/results
-c, --continue         resume newest session
-r, --resume <id>      resume specific session
    --yolo             allow all tool calls (same as --permissions yolo)
    --mode <m>         code (default) or chat
    --permissions <l>  manual (default), auto-safe, or yolo
    --sandbox <mode>   none (default), auto, bwrap, docker, podman
    --hooks <path>     hook config JSON/JSONC
    --mcp-config <p>   MCP server config JSON/JSONC
    --git-checkpoints  git checkpoint before each REPL turn
    --worktree         run in a fresh git worktree
    --explain          print plain-English trace narration to stderr
    --max-cost <usd>   stop when session spend reaches this amount
    --workflow <name>  force a workflow (or auto)
    --tui              use the full-screen Textual TUI
    --plain            use the plain ANSI REPL instead of the TUI
-h, --help             show help
```

On an interactive TTY, `python -m haaarrr` launches the Textual TUI by default; `--plain` forces the classic REPL and non-TTY/headless runs never start the TUI. `textual>=8.0` is a runtime dependency.

Examples:

```bash
# Cheap read-only smoke test
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash \
  -p "Read README.md and list the tools in one line"

# Headless write + bash with sandbox and trajectory
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash \
  --yolo --sandbox bwrap --json --trajectory /tmp/opencode/run.jsonl \
  -p "Create hello.py that prints hi, run it, and reply with the output"

# Attach a document or image from inside the project
.venv/bin/python -m haaarrr -m anthropic/claude-haiku-5.5 \
  --attach docs/PROGRESS.md --attach screenshot.png \
  -p "Summarize the attached material"

# Workflow + explain + budget
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash \
  --workflow routing --explain --max-cost 0.05 \
  -p "Compare and summarize the two largest Python files"
```

## Slash commands (REPL and TUI)

```text
/help
/clear
/compact
/mode [code|chat]
/permissions [manual|auto-safe|yolo]
/undo
/workflow [auto|name]
/skill [name]
/skills [name]
/attach <path>
/detach
/sessions
/theme [dark|light]
/exit
```

TUI-specific keys: Enter sends, Shift+Enter inserts a newline, Up/Down navigates input history at the first/last line, Tab completes slash commands/skills, Ctrl+C aborts the active turn (or clears input), Ctrl+D quits, Ctrl+S opens the session picker, Ctrl+F searches the transcript, PageUp/PageDown scrolls, F1 opens the command palette, F2 toggles the sidebar, F4 cycles the theme, and `/help` opens the keybinding/command/skill modal. Permission requests open a modal with `y` Allow once, `a` Always allow, `n`/Esc Deny.

The main transcript stays focused on user/assistant messages. The right sidebar contains **Files** (collapsible project tree with `[R]`/`[W]`/`[E]` trace markers; clicking a file opens the tabbed viewer) and the scrolling **Workflow** log (tool cards/diffs/results, workflow steps, turn notices, streamed thinking). Compact clickable bottom widgets show **Usage** (cost + context window) and **Activity** (active tools + active agents/subagents); clicking either opens a detailed modal. The Activity modal includes an interactive agent/subagent diagram whose cards reveal the task prompt on hover or click. The file viewer supports multiple tabs, Quick Open (`Ctrl+P`), folding, outline jumps, in-file find/go-to-line, wrap/line-number/spacing controls, reload and external editor launch.

`/attach` paths are resolved with the same project path jail as file tools, so files must be inside the current project directory. `/skill <name>` applies the skill body to the next user message.

### TUI environment

```bash
# Initial theme: dark (default) or light. F4 cycles themes at runtime.
# HAAARRR_THEME=dark

# External editor used by the viewer's `o` action. VS Code/Codium/Cursor get a
# file:line:column jump; other commands receive the absolute path.
# HAAARRR_EXTERNAL_EDITOR=code --wait
```

If `HAAARRR_EXTERNAL_EDITOR` is unset, the viewer tries `VISUAL`, then `EDITOR`, then `code`/`codium`/`cursor`, then `xdg-open`.

## Permission config (`.haaarrr/permissions.json` or JSONC)

```json
{
  "rules": [
    {"tool": "bash", "pattern": "git status*", "decision": "allow"},
    {"tool": "bash", "pattern": "git push*", "decision": "ask"}
  ],
  "policies": [
    {"tool": "bash", "pattern": "rm -rf *", "decision": "deny"},
    {"tool": "bash", "pattern": "sudo *", "decision": "deny"}
  ]
}
```

- `rules`: normal allow/ask/deny rules; deny wins over allow, then ask.
- `policies`: hard-deny policies; always win, even over `yolo` or saved approvals.
- Saved “always allow” responses persist to `.haaarrr/approvals.json` (or `HAAARRR_APPROVALS_FILE`); saved approvals never override policies.
- Missing config files are treated as empty.

## Hooks config (`.haaarrr/hooks.json` or JSONC)

```json
{
  "PreToolUse": [
    {"matcher": "^bash$", "command": "./guard.sh", "timeout": 30, "name": "guard"}
  ],
  "PostToolUse": [
    {"matcher": "^write_file$", "command": "python3 log_tool.py"}
  ],
  "PermissionRequest": [
    {"matcher": "^bash$", "command": "./permission_policy.py"}
  ]
}
```

Supported events: `PreToolUse`, `PostToolUse`, `PermissionRequest`, `PreCompact`, `PostCompact`, `SessionStart`, `SessionEnd`, `UserPromptSubmit`, `Stop`.

Hook scripts receive a JSON payload on stdin including `hook_event_name` and event fields (`tool`, `input`, `result`, `subject`, `cwd`, etc.). Exit code 2 or any non-zero exit blocks/fails closed. JSON stdout can return:

```json
{"decision": "allow|deny|ask", "reason": "why", "updatedInput": {"path": "new.txt"}}
```

`updatedInput` on `PreToolUse` replaces the tool arguments before validation/execution.

## MCP config (`.haaarrr/mcp.json` or JSONC)

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "node",
      "args": ["/path/to/mcp-server.js"],
      "env": {"NODE_ENV": "production"},
      "cwd": ".",
      "timeout": 30
    }
  }
}
```

Current transport is **stdio** (newline-delimited JSON-RPC). haaarrr performs `initialize`, `notifications/initialized`, `tools/list`, and `tools/call`; remote tools appear as `<server>_<tool>`. Tools annotated with `readOnlyHint` are treated as read-only.

## Sandbox modes

- `none`: normal `bash` process.
- `auto`: use `bwrap`, then `docker`, then `podman` if available; otherwise run normally.
- `bwrap`: require bubblewrap; read-only host root, writable project directory, isolated network unless `HAAARRR_SANDBOX_NETWORK=true`.
- `docker` / `podman`: run the configured image with the project mounted at `/workspace`; network disabled unless enabled via env.

Explicit requested wrappers fail with a tool error if missing instead of silently running unsandboxed.

## Git checkpoints and worktrees

- `--git-checkpoints` / `HAAARRR_GIT_CHECKPOINTS=true`: before each REPL turn, create a dangling git commit capturing the whole working tree (no branch move, no stash). `/undo` first restores in-memory per-file snapshots, then falls back to the latest git checkpoint.
- `--worktree`: create a new branch + `git worktree` under `.haaarrr/worktrees/` and run the agent there; the main checkout is untouched. Requires a git repo with at least one commit.

## Attachments

Supported by `--attach` / `-a` and `/attach`:

- Images: `.png`, `.jpg`/`.jpeg`, `.gif`, `.webp` → base64 image blocks for OpenRouter/Anthropic.
- Text/code: `.txt`, `.md`, `.csv`, `.tsv`, `.json`, `.jsonl`, `.yaml`, `.yml`, `.toml`, `.xml`, source code, etc.
- Documents: `.html`/`.htm`, `.pdf`, `.docx`, `.xlsx`/`.xlsm`, `.pptx`, `.odt`/`.ods`/`.odp`, `.rtf`.
- Limits: 20 MB per file; extracted document text capped at 100k characters; paths must stay inside the project.

PDF extraction uses `pdftotext` when installed, with a basic stream fallback; DOCX/XLSX/PPTX/ODF use Python stdlib zip/XML parsing (no extra dependencies).

## Eval harness and trajectories

```bash
.venv/bin/python -m haaarrr.evals \
  --model deepseek/deepseek-v4.1-flash \
  --output /tmp/opencode/eval-runs
```

Built-in tasks: `read_and_answer`, `create_script`, `fix_bug`, `edit_readme`. Results include pass/fail, token usage, cost, duration, and JSONL trajectory paths; `results.json` is written to the output directory.

`--trajectory <path>` on the normal CLI writes JSONL records for messages, stream events, tool starts/ends, optional trace events, and final result. `-p --json` includes text, stop reason, usage (input/output/cache/cost), error, iterations, and session ID.
