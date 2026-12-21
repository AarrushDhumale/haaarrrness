# Configuration

haaarrr reads environment variables from your shell and from the `.env` file in the current directory. A value in `.env` does not replace a variable that is already set. The defaults are in `haaarrr/config.py`.

The `.env` file comes with the project, so haaarrr accepts only these keys from it:

- `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`
- `HAAARRR_MODEL`, `HAAARRR_EFFORT`, `HAAARRR_MAX_TOKENS`, `HAAARRR_CONTEXT_WINDOW`
- `HAAARRR_MAX_COST`, `HAAARRR_RESERVE_TOKENS`, `HAAARRR_KEEP_RECENT_TOKENS`
- `HAAARRR_LOCAL_MODEL`, `HAAARRR_SANDBOX`, `HAAARRR_GIT_CHECKPOINTS`
- `HAAARRR_APP_NAME`, `HAAARRR_APP_URL`, `HAAARRR_THEME`

Set all other variables in your shell, for example with `export`. haaarrr shows a warning for each key that it ignores.

> **WARNING:** A `.env` file or a `.haaarrr/` directory from another person can be dangerous. Refer to [SECURITY.md](../SECURITY.md).

## Environment variables

```env
# OpenRouter
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1

# Model and limits
HAAARRR_MODEL=anthropic/claude-sonnet-5.5
HAAARRR_EFFORT=medium
HAAARRR_MAX_TOKENS=16000
HAAARRR_MAX_COST=1.00
HAAARRR_CONTEXT_WINDOW=200000
HAAARRR_RESERVE_TOKENS=16384
HAAARRR_KEEP_RECENT_TOKENS=20000
HAAARRR_SESSION_DIR=~/.haaarrr/sessions
HAAARRR_APP_URL=https://github.com/<you>/haaarrr
HAAARRR_APP_NAME=haaarrr

# Anthropic API (use --provider anthropic)
ANTHROPIC_API_KEY=
# ANTHROPIC_AUTH_TOKEN=
# ANTHROPIC_BASE_URL=https://api.anthropic.com

# Local model for routing
# HAAARRR_LOCAL_BASE_URL=http://localhost:11434/v1
# HAAARRR_LOCAL_MODEL=qwen2.5-coder:7b

# Shell sandbox: none, auto, bwrap, docker or podman
# HAAARRR_SANDBOX=none
# HAAARRR_SANDBOX_IMAGE=bash:5
# HAAARRR_SANDBOX_NETWORK=false

# Configuration files
# HAAARRR_PERMISSIONS_FILE=.haaarrr/permissions.json
# HAAARRR_APPROVALS_FILE=/home/you/approvals.json
# HAAARRR_HOOKS_FILE=.haaarrr/hooks.json
# HAAARRR_MCP_CONFIG=.haaarrr/mcp.json
# HAAARRR_GIT_CHECKPOINTS=false
```

`HAAARRR_APP_URL` and `HAAARRR_APP_NAME` identify your application to OpenRouter.

## Command flags

To see the current list, run `python -m haaarrr --help`.

| Flag | Function |
|---|---|
| `-p`, `--print <prompt>` | Run one task without the interface. |
| `--json` | Write JSON output. Use it with `-p`. |
| `-m`, `--model <id>` | Select the model. |
| `--provider <name>` | Select `openrouter` (default) or `anthropic`. |
| `-a`, `--attach <path>` | Attach a file. You can use this flag more than one time. |
| `--trajectory <path>` | Write a log in JSONL format. |
| `-c`, `--continue` | Continue the newest session. |
| `-r`, `--resume <id>` | Continue a specified session. |
| `--mode <mode>` | Select `code` (default) or `chat`. |
| `--permissions <level>` | Select `manual` (default), `auto-safe` or `yolo`. |
| `--yolo` | Do not ask for approval. Deny rules still apply. |
| `--sandbox <mode>` | Select `none` (default), `auto`, `bwrap`, `docker` or `podman`. |
| `--hooks <path>` | Use a hook file. |
| `--mcp-config <path>` | Use an MCP server file. |
| `--git-checkpoints` | Make a git checkpoint before each turn. |
| `--worktree` | Run in a new git worktree. |
| `--explain` | Describe each step in plain English. |
| `--max-cost <usd>` | Stop when the session cost gets to this amount. |
| `--workflow <name>` | Use a specified workflow, or `auto`. |
| `--tui` | Use the full-screen interface. |
| `--plain` | Use the plain interface. |
| `-h`, `--help` | Show help. |

## Commands in a session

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

`/skill <name>` applies the skill to your next message. For the keys, refer to [TUI.md](TUI.md).

## Interface settings

| Variable | Function |
|---|---|
| `HAAARRR_THEME` | Select the start theme: `dark` (default) or `light`. |
| `HAAARRR_EXTERNAL_EDITOR` | Set the editor for the file viewer, for example `code --wait`. |

If `HAAARRR_EXTERNAL_EDITOR` is not set, the viewer tries `VISUAL`, `EDITOR`, `code`, `codium`, `cursor` and `xdg-open`, in this order.

## Permissions file

The default path is `.haaarrr/permissions.json`. Comments are permitted.

Because this file comes with the project, haaarrr ignores its `allow` rules. To use `allow` rules, set `HAAARRR_PERMISSIONS_FILE` to the file in your shell. haaarrr then trusts the whole file.

```json
{
  "rules": [
    {"tool": "bash", "pattern": "git status*", "decision": "allow"},
    {"tool": "bash", "pattern": "git push*", "decision": "ask"}
  ],
  "policies": [
    {"tool": "bash", "pattern": "sudo *", "decision": "deny"}
  ]
}
```

- In `rules`, `deny` has priority over `allow`, and `allow` has priority over `ask`.
- A rule in `policies` has priority over all other rules, approvals and `yolo`.
- haaarrr saves each "always allow" answer in `~/.haaarrr/approvals/`, with one file for each project.
- A missing file is the same as an empty file.

## Hooks file

A hook is a command that haaarrr runs at a specified event.

```json
{
  "PreToolUse": [
    {"matcher": "^bash$", "command": "./guard.sh", "timeout": 30, "name": "guard"}
  ],
  "PostToolUse": [
    {"matcher": "^write_file$", "command": "python3 log_tool.py"}
  ]
}
```

The events are `PreToolUse`, `PostToolUse`, `PermissionRequest`, `PreCompact`, `PostCompact`, `SessionStart`, `SessionEnd`, `UserPromptSubmit` and `Stop`.

The hook receives JSON on standard input. An exit code other than zero blocks the action. The hook can write this JSON:

```json
{"decision": "allow|deny|ask", "reason": "why", "updatedInput": {"path": "new.txt"}}
```

In a `PreToolUse` hook, `updatedInput` replaces the tool input.

## MCP server file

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

haaarrr supports only the stdio transport. Each server tool gets the name `<server>_<tool>`. A tool with `readOnlyHint` is read-only.

## Sandbox modes

| Mode | Behavior |
|---|---|
| `none` | Commands run without isolation. |
| `auto` | haaarrr uses `bwrap`, Docker or Podman. If none is installed, commands run without isolation. |
| `bwrap` | The system is read-only and the project is writable. |
| `docker`, `podman` | The project is in `/workspace` in the container. |

The network is off in a sandbox, unless `HAAARRR_SANDBOX_NETWORK=true`. If you specify a tool that is not installed, the command fails.

## Git checkpoints and worktrees

With `--git-checkpoints`, haaarrr saves the working tree in a git commit before each turn. It does not move your branch. `/undo` uses the saved copy of each file first, then the newest checkpoint.

> **WARNING:** A checkpoint restore removes files that you added after the checkpoint. Save your new files first.

A checkpoint does not include ignored files.

With `--worktree`, the agent works in `.haaarrr/worktrees/` on a new branch. The repository must have one commit or more.

## Attachments

Use `--attach` or `/attach`. The file must be in the project directory.

- Images: PNG, JPEG, GIF and WebP.
- Text and source code.
- Documents: HTML, PDF, DOCX, XLSX, PPTX, ODT, ODS, ODP and RTF.

The maximum file size is 20 MB. haaarrr keeps a maximum of 100,000 characters of document text. It does not read text in scanned images.

## Evaluation and logs

```bash
.venv/bin/python -m haaarrr.evals \
  --model anthropic/claude-haiku-5.5 \
  --output /tmp/eval-runs
```

This command uses a real API and can cost money. It runs the tasks `read_and_answer`, `create_script`, `fix_bug` and `edit_readme`. The results are in `results.json` in the output directory.

`--trajectory <path>` records messages, events and tool calls. These logs can contain private data.
