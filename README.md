# haaarrr

A small coding agent for the terminal, built from scratch in Python.

This repo started as a hands-on way to learn how AI coding agents work: a tiny agent loop grown stage by stage into a harness with tools, permissions, undo checkpoints, context compaction, local-model routing, workflows, subagents and skills. Every piece is small and typed, and the test suite runs offline.

> **Where things stand:** Stages 1–11 are implemented plus a full-screen Textual TUI, and all **319 tests pass** (`mypy` strict clean). Beyond the core stages, the repo includes token-budget compaction, persistent permissions/policies/approvals, optional shell sandboxing (`bwrap`/Docker/Podman), git checkpoints and worktrees, MCP stdio tools, lifecycle hooks, an eval/trajectory harness, a lightweight repo map/symbol search, and multimodal image/document attachments. See [docs/PROGRESS.md](docs/PROGRESS.md) for the exact state.

## What you get

An agent you can talk to in your terminal:

```bash
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash
> find why the truncation test is failing and fix it
```

Under the hood it:

- runs as a full-screen TUI on a terminal (clean streaming chat, a dedicated Workflow log, clickable usage/activity widgets, a tabbed file viewer, permission modals, session picker) or the plain ANSI REPL with `--plain`
- streams replies from an LLM over plain HTTP (OpenRouter, native Anthropic Messages, or a local Ollama-compatible model)
- reads, searches, maps symbols, writes and edits files, and runs shell commands
- asks before doing risky things, supports permission rules/policies/levels, and can undo edits (in-memory and optionally git-backed)
- remembers conversations as JSONL sessions, compacts long ones, and trims/dedupes repeated context
- narrates actions in plain English with `--explain` and optional trace/trajectory logs
- routes easy/cheap steps to a local model when configured and escalates failures to remote
- picks or runs six workflows, spawns scoped subagents, and loads skills on demand
- connects to local MCP servers, runs lifecycle hooks, and accepts images/PDF/DOCX/XLSX/PPTX/ODF/HTML/text attachments

There is no agent framework in the middle — just a few thousand lines of Python you can read end to end.

## How it fits together

```
   You
    │
    ▼
 CLI / REPL  ──►  agent loop  ──►  model provider  ──►  LLM API
                        │                 │
                        │                 └── streams text, reasoning, tool calls
                        ▼
                     tools  ──►  read / list / grep / repo_map / search_symbols
                        │         write / edit / bash (optional sandbox) / extract / skills
                        ▼
            permissions · checkpoints · hooks · MCP · context · budget · trace
```

The **loop** sends the conversation and available tools to a model. When the model asks for a tool, the loop runs it (read-only calls in parallel when safe), adds the results back and repeats — until the model answers without another tool. Everything else hangs off that core.

For the detailed pipeline, contracts and module map, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Getting started

Requires Python 3.11+, git, and optionally ripgrep (`sudo apt install ripgrep`) for the `grep` tool. Optional sandbox wrappers: `bwrap`, Docker or Podman. Optional PDF helper: `pdftotext` (a basic fallback exists).

```bash
cd /home/aarrush/personal/projects/haaarrr
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env      # then add OPENROUTER_API_KEY from openrouter.ai/keys
chmod 600 .env
```

Then:

```bash
# Run the whole suite (319 passing, offline — no API key needed)
.venv/bin/pytest -q

# Run one section's tests
.venv/bin/pytest -k "1_2a"

# Type-check (strict)
.venv/bin/mypy haaarrr tests

# Offline efficiency benchmark
.venv/bin/python scripts/benchmark.py

# Try the CLI
.venv/bin/python -m haaarrr --help
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash \
  -p "explain what scripts/benchmark.py does"
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash
```

Tests use recorded SSE fixtures, `FakeProvider`/`EchoProvider` and `httpx.MockTransport`, so they run offline. A key is only needed for live model calls.

## Usage at a glance

### Interactive TUI (default on a terminal)

```bash
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash        # launches the Textual TUI on a TTY
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash --plain # plain ANSI REPL
```

TUI features: clean chat transcript with throttled streaming markdown replies, a dedicated **Workflow** scrolling panel for tool cards/diffs/results, workflow steps, turn notices and streamed thinking, permission modal (once/always/deny), multiline composer with input history and slash-command/skill completion hints, status bar (model/mode/permissions/workflow/session/routing/sandbox/git/attachments), and a right sidebar with **Files** (collapsible directory tree with read/write/edit trace markers; click a file to open a tabbed viewer: syntax-highlighted code or rendered Markdown, multi-file tabs + Quick Open (`Ctrl+P`), foldable functions/loops with gutter chevrons, Outline jump dropdown, in-file find/go-to-line, wrap/line-number/spacing controls, reload, and external editor launch). Clickable bottom widgets show compact **Usage** (cost + context window) and **Activity** (currently running tools + active agents/subagents); clicking each opens its detailed modal, with Activity showing a boxed, connecting agent/subagent diagram whose cards reveal each agent's full task on hover or click. Also transcript search (`Ctrl+F`), PageUp/PageDown scrolling, session picker with keyboard navigation, dark/light themes (`/theme`, `F4`), responsive sidebar (`F2` toggles it; hidden on narrow terminals), transcript pruning, slash commands including `/skills` (lists each skill with its description), `/help` modal, `/sessions`, Ctrl-C abort, Ctrl-D quit.

### Plain REPL

```bash
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash --plain
```

Useful slash commands:

```text
/help
/clear
/compact
/mode code|chat
/permissions manual|auto-safe|yolo
/undo
/workflow auto|<name>
/skill <name>
/skills [name]
/attach <path>
/detach
/sessions
/theme dark|light
/exit
```

### Headless and JSON

```bash
# Read-only smoke test
.venv/bin/python -m haaarrr -m anthropic/claude-haiku-5.5 \
  -p "Read README.md and list the tools in one line"

# Write/bash with sandbox, JSON result and trajectory
.venv/bin/python -m haaarrr -m deepseek/deepseek-v4.1-flash \
  --yolo --sandbox bwrap --json --trajectory /tmp/opencode/run.jsonl \
  -p "Create hello.py that prints hi, run it, and reply with the output"
```

Key flags: `--tui`, `--plain`, `--mode`, `--permissions`, `--yolo`, `--sandbox`, `--hooks`, `--mcp-config`, `--git-checkpoints`, `--worktree`, `--attach`, `--trajectory`, `--explain`, `--max-cost`, `--workflow`, `--provider`, `-c`, `-r`, `--json`.

Full configuration schemas and examples for permissions, hooks, MCP, sandbox, attachments and evals live in [docs/CONFIG.md](docs/CONFIG.md).

### Evals

```bash
.venv/bin/python -m haaarrr.evals \
  --model deepseek/deepseek-v4.1-flash \
  --output /tmp/opencode/eval-runs
```

Runs built-in isolated tasks (`read_and_answer`, `create_script`, `fix_bug`, `edit_readme`), records pass/fail, tokens/cost/timing and JSONL trajectories.

## What is in the project

- **Agent loop** — streaming responses, parallel read-only tool batches, stopping rules, interrupts, hooks
- **Providers** — hand-written SSE parsing, OpenRouter and native Anthropic adapters, retries, prompt caching, reasoning round-trip
- **Tools** — `read_file`, `list_files`, `grep`, `repo_map`, `search_symbols`, `write_file`, `edit_file`, `bash`, optional `extract`, `use_skill`, `task`, MCP tools
- **Safety** — path jail, permission rules/policies/levels, saved approvals, shell classifier, checkpoint/`/undo`, optional `bwrap`/Docker/Podman shell sandbox
- **Context** — JSONL sessions/resume, token-budget structured compaction, overflow recovery, stale-result trimming, read dedupe, token/cost budgets
- **Control** — code/chat modes, local-vs-remote routing with escalation, six workflows + selector, scoped subagents/agent tree, 11 built-in skills
- **UI** — Textual full-screen TUI (clean streaming chat, Workflow log for tools/diffs/notices/thinking, tabbed file viewer, clickable usage/activity widgets, agent diagram, permission/session modals) plus plain ANSI REPL for fallback/scripts
- **Integrations** — stdio MCP client, lifecycle hooks, multimodal attachments, trajectory logs, eval harness, git checkpoints/worktrees

## Documentation

| Doc | What it covers |
|---|---|
| [docs/ROADMAP.md](docs/ROADMAP.md) | All stages, reading list, and current status of each stage |
| [docs/PROGRESS.md](docs/PROGRESS.md) | What is implemented right now, test layout, invariants, and next work |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Internal design: pipeline, contracts, module map, subsystems |
| [docs/DESIGN.md](docs/DESIGN.md) | Why the harness is built this way: edit format, permissions, compaction, routing, extensions |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | How the efficiency work is measured and the reference numbers |
| [docs/CONFIG.md](docs/CONFIG.md) | CLI flags, `.env` settings, permissions/hooks/MCP files, sandbox, attachments, evals |
| [docs/TUI_PLAN.md](docs/TUI_PLAN.md) | Full-screen Textual TUI architecture, implemented features, and future ideas |

## Reading

- Thorsten Ball, [How to Build an Agent](https://ampcode.com/how-to-build-an-agent)
- Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) and [Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- Aider, [Edit formats](https://aider.chat/docs/more/edit-formats.html)
- [12-Factor Agents](https://github.com/humanlayer/12-factor-agents)
- OpenRouter docs: [streaming](https://openrouter.ai/docs/api/reference/streaming), [tool calling](https://openrouter.ai/docs/guides/features/tool-calling), [prompt caching](https://openrouter.ai/docs/guides/best-practices/prompt-caching)
- Ollama's [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)

The full list, organised by stage, is in [docs/ROADMAP.md](docs/ROADMAP.md).

## License

Not set yet.
