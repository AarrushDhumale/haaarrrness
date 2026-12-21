# Progress log / session handoff

Last updated: 2026-12-21.

This file records the current state so a new session — human or agent — can continue without re-reading old conversations. [docs/ROADMAP.md](ROADMAP.md) is the stage-by-stage curriculum; this file records what is actually implemented, tested, and still open.

## Where things stand

- **Repo:** `github.com/AarrushDhumale/haaarrrness`, branch `main`.
- **Latest feature commit at handoff:** `f8f7d30` — `Redesign TUI workflow viewer and agent diagram`.
- **Stages:** **1–11 are implemented and tested**, plus the **full-screen Textual TUI** with a clean conversation transcript, dedicated Workflow log, tabbed file viewer, clickable usage/activity widgets, themes and an interactive agent diagram.
- **Tests:** **319 of 319 tests pass** (`256` scaffold tests + `43` extension tests + `20` TUI tests).
- **Type checking:** `mypy haaarrr tests` is clean under strict mode.
- **Benchmark script:** `.venv/bin/python scripts/benchmark.py` runs offline and reproduces the reference numbers in [BENCHMARKS.md](BENCHMARKS.md).
- **Local working tree note:** `hello.py` has an uncommitted local edit (test artifact), and `.gitignore` has a local `hello.py` ignore entry. The ignore entry has no effect while `hello.py` is tracked. Both are intentionally left alone; check with the user before committing, reverting or overwriting them.

### Resume checklist for a new session

```bash
cd /home/aarrush/personal/projects/haaarrr
git status --short
git log --oneline -5
.venv/bin/pytest -q             # expected: 319 passed
.venv/bin/mypy haaarrr tests    # expected: clean
.venv/bin/python -m haaarrr --help
```

1. Read this file for state/invariants, [CONFIG.md](CONFIG.md) for runtime flags/config formats, and [TUI_PLAN.md](TUI_PLAN.md) for TUI details/follow-ups.
2. Run the suite/mypy before editing; keep the tests as the specification and preserve the unrelated local `hello.py` and `.gitignore` changes.
3. Ask the user which open item to take next (see "Still open / possible next work" below) before making broad changes.
4. Live API testing uses `.env` (gitignored) and cheap models, e.g. `deepseek/deepseek-v4.1-flash` or `anthropic/claude-haiku-5.5`; never commit `.env` or print keys.
5. After a green change, follow the repo commit convention: one short line, no body/trailers/attribution, then push to `origin main`.

### Handoff summary (2026-12-21)

- **TUI conversation/workflow separation:** main chat now shows user/assistant messages and slash-command responses only. Tool cards/diffs/results, workflow steps, turn notices, budget/abort/compaction messages and streamed thinking live in the sidebar **Workflow** scrolling log (`panels.py::WorkflowLog`, `widgets.py::WorkflowPrompt`, `widgets.py::ThinkingBlock`).
- **Bottom widgets:** compact clickable **Usage** (cost + context window) and **Activity** (active tools + active agents/subagents) chips; clicking opens detailed modals (`UsageDetailModal`, `ActivityDetailModal`).
- **Diagrammatic agents:** `agents_view.py` renders a virtual main-agent root plus subagent cards connected with tree arrows. Cards are hover/click selectable and expose each agent's stored task prompt; `AgentNode` now carries `task`, and `SubagentRunner` records the child prompt.
- **File viewer:** session-persistent multi-file tabs, Quick Open (`Ctrl+P`), code folding, outline jumps, in-file find/go-to-line, wrap/line-number/spacing controls, reload and external editor launch. Markdown renders with Rich; code uses Pygments.
- **Slash/keyboard surface:** controller-owned commands (`/skills`, `/theme`, etc.), Tab completion/hints, transcript search, PageUp/PageDown, responsive sidebar, dark/light themes and keyboard session-picker navigation.
- **Verification at handoff:** `319` tests pass and `mypy --strict` is clean.

### Implemented core (Stages 1–11)

| Stage | What is implemented |
|---|---|
| 1 | Minimal agent loop, hand-written SSE parser, OpenRouter Chat Completions adapter, request/stream event translation, tool execution, read/list/bash tools, system prompt, CLI wiring, plain REPL |
| 2 | Write/edit/grep tools, read-before-write/edit guards, path jail, truncation, bash timeout/abort process groups, permission rules, REPL permission prompt, Ctrl-C abort |
| 3 | Prompt caching for Anthropic models on OpenRouter, reasoning effort + thinking/reasoning-details round-trip, optional native Anthropic Messages adapter and `--provider` |
| 4 | Append-only JSONL sessions (`-c`/`-r`), compaction persisting replacement history, `AGENTS.md`/`CLAUDE.md` project instructions, REPL `/compact` and overflow recovery |
| 5 | `code`/`chat` modes, `manual`/`auto-safe`/`yolo` permission levels, shell command classifier, checkpoint/`/undo`, CLI mode/permission flags |
| 6 | Plain-English tool/command explanations, `Tracer` event bus, Rich workflow/agent-tree renderers, `--explain` narration |
| 7 | Local Ollama-compatible health check, heuristic task classification, `Router`, `RoutedProvider` with local→remote escalation and per-tier accounting, CLI wiring for local compaction |
| 8 | Six workflow patterns (`prompt_chain`, routing, parallel sections, vote, orchestrator-workers, evaluator-optimizer), model selector with heuristic fallback, `/workflow`, forced `--workflow` execution |
| 9 | Spawn policy/hard limits, scoped child registries, writer serialization, `TaskTool`, `SubagentRunner`, agent-tree cost/task tracking, `task` wired into code mode |
| 10 | Counting benchmark provider/table, parallel read-only tool batches in `run_turn`, retrying provider with jittered backoff, stale-result trimming, read dedupe, budget/cost enforcement |
| 11 | `SKILL.md` parser/loader and prompt section, `use_skill` tool, `/skill`, 11 built-in skills, JSON-schema `extract` tool with validation retry |

### Added high-priority extensions

- **Advanced compaction:** token-budget splitting, structured summary format, read/modified file tracking, previous-summary carryover, REPL overflow compact-and-retry, `should_compact_budget`.
- **Persistent permissions:** JSON/JSONC rules + hard-deny policies (`load_permission_config`), durable project approvals (`ApprovalStore`), improved shell classifier, policy denies beat `yolo`.
- **Optional OS shell sandbox:** `haaarrr/sandbox.py` wrapping `bash` with `bwrap`, Docker, or Podman; `--sandbox` and `HAAARRR_SANDBOX*`.
- **Git-backed recovery:** `haaarrr/git_checkpoints.py` dangling whole-tree commit checkpoints, `--git-checkpoints`, and isolated `--worktree` runs.
- **MCP stdio client:** `haaarrr/mcp.py` JSON-RPC client (`initialize`, `tools/list`, `tools/call`) and MCP tools registered through `--mcp-config`.
- **Hooks:** `haaarrr/hooks.py` JSON/exit-code hook runner for `PreToolUse`, `PostToolUse`, `PermissionRequest`, `PreCompact`, `PostCompact`, `SessionStart`, `SessionEnd`, `UserPromptSubmit`, `Stop`, integrated with loop/permissions/REPL.
- **Eval + trajectories:** `haaarrr/evals.py` built-in isolated tasks, result summaries, JSONL trajectories; CLI `--trajectory` and richer `-p --json`.
- **Repo map / symbol search:** `haaarrr/repo_map.py` with Python AST + regex extraction for common languages, plus `repo_map` and `search_symbols` read-only tools (no new dependencies).
- **Multimodal attachments:** `ImageBlock` support in OpenRouter/Anthropic adapters; `haaarrr/attachments.py` reads images (png/jpg/gif/webp) and documents (text/code, HTML, PDF, DOCX, XLSX, PPTX, ODT/ODS/ODP, RTF); CLI `--attach` and REPL `/attach`, `/detach`.
- **Full-screen TUI (`haaarrr/ui/tui/`):** Textual app with pruned clean chat transcript (user/assistant replies, throttled markdown), dedicated **Workflow** scrolling panel for tool cards/diffs/results, workflow steps, turn notices and streamed thinking, permission modal (`y`/`a`/`n`), multiline composer with history and slash-command/skill hints, status bar (model, mode, permissions, workflow, session, routing, sandbox, git checkpoints, attachments), right sidebar with **Files** (collapsible directory tree + tabbed/foldable code & Markdown viewer with Quick Open, outline, find/go-to-line, wrap/zoom, reload and external open), and clickable bottom **Usage** (cost + context) and **Activity** (active tools + active agents/subagents) widgets that open detailed modals. Detailed Activity includes a boxed, connected agent/subagent diagram with hover/click task details. Also single-source controller slash commands including `/skills` descriptions and `/theme`, `/help` modal, `/sessions` keyboard picker, transcript search (`Ctrl+F`), PageUp/PageDown, responsive sidebar (`F2`), dark/light themes (`F4`), Ctrl+C abort, Ctrl+D quit. CLI launches TUI by default on a TTY; `--tui` forces it, `--plain` keeps the ANSI REPL.

## Test layout

| Area | Tests |
|---|---|
| Stages 1–2 core loop/tools/SSE/permissions | 111 |
| Stage 3 providers/anthropic | 23 |
| Stage 4 sessions/compaction/prompt | 19 |
| Stage 5 modes/levels/safety/checkpoints/CLI | 25 |
| Stage 6 explain/trace/flow | 13 |
| Stage 7 routing | 8 |
| Stage 8 workflows/commands | 16 |
| Stage 9 spawn/tree | 11 |
| Stage 10 efficiency | 13 |
| Stage 11 skills/extract | 12 |
| App integration (`test_app.py`) | 5 |
| High-priority extensions (`*advanced`, sandbox, git, hooks, mcp, evals, repo_map, multimodal) | 43 |
| TUI (`test_tui.py`) | 20 |
| **Total** | **319** |

## Setup and commands

```bash
cd /home/aarrush/personal/projects/haaarrr
cp .env.example .env          # add OPENROUTER_API_KEY or ANTHROPIC_* if needed
.venv/bin/pytest -q           # 319 passed
.venv/bin/mypy haaarrr tests  # strict, clean
.venv/bin/python scripts/benchmark.py
.venv/bin/python -m haaarrr --help
.venv/bin/python -m haaarrr.evals --help
```

- Python venv is Python 3.14.4; `pyproject.toml` type target is Python 3.11 syntax.
- The suite uses fixtures, `FakeProvider`, `EchoProvider` and `httpx.MockTransport`; it needs no API key or network.
- Live API runs need `.env` keys; `.env` is gitignored and must never be committed.
- `rg` (ripgrep) is required by the `grep` tool; `bwrap`/Docker/Podman are optional for `--sandbox`; `pdftotext` is optional for PDF extraction (with a fallback parser).

## Important decisions and invariants

- **Tests are the specification.** Keep every existing test green and add tests for new behavior.
- **Provider contract:** `stream()` and `run_turn` return failures as events/results, not exceptions.
- **Tool-result protocol:** all tool results for one assistant message go into one user message in call order.
- **Compaction boundaries:** never split a tool_use from its tool_result; keep recent history starting at a real user message.
- **Permissions:** deny/hard-deny policies beat allows and `yolo`; headless asks are denied by default.
- **Context efficiency:** `run_turn` sends trimmed/deduped history copies; session history itself stays intact until compaction.
- **Commit style:** one short line, no body/trailers/attribution.
- **Never commit:** `.env`, `.venv`, caches, `node_modules`. The private answer key outside the repo must never be pushed here.

## Still open / possible next work

- **Stage 15 — server mode / gateway:** not implemented (HTTP/SSE server + clients or chat bot gateway).
- **Stage 13/14 depth:** MCP currently stdio-only; eval harness has small built-in tasks, not full Terminal-Bench/SWE-bench Docker subsets.
- **TUI follow-ups:** workflow flow-chart modal/panel, dedicated visual skill picker, configurable/custom themes beyond dark/light. (Slash completion hints, collapsible file tree + tabbed foldable file viewer, responsive layout, keyboard session picker, transcript search/pruning, and theming are implemented.)
- **Optional enhancements:** session branching/fork/export, full LSP/language-server integration, richer repo map (tree-sitter), provider OAuth/subscription auth, MCP HTTP/SSE transports, docs site/demo GIF.
- **Housekeeping:** decide whether repo should be public, add `LICENSE` (MIT suggested), add CI workflow running `pytest` + `mypy`, record a demo GIF.

## Historical note

The original 255-test scaffold and private reference implementation (`../haaarrr-answer-key`) existed before this repository reached full green. The answer key is reference material only and is not part of this repo or its history.
