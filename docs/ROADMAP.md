# haaarrr roadmap

Each stage lists what to read first, the `TODO(x.y)` ids to fill in, and a "done when" check.
Run one step's tests with `.venv/bin/pytest -k "2_1"` (test names look like `test_2_1a_...`).

## Current status (2026-12-21)

- **Stages 1–11 + full-screen TUI: implemented and tested.** Full suite: **319 passed**, `mypy` strict clean. The TUI now separates conversation from workflow output and includes a tabbed file viewer, clickable usage/activity widgets, themes and an interactive agent diagram.
- **High-priority extensions:** token-budget structured compaction, persistent permission rules/policies/approvals, optional shell sandbox (`bwrap`/Docker/Podman), git checkpoints/worktrees, MCP stdio client, lifecycle hooks, eval/trajectory harness, repo map/symbol search, multimodal image/document attachments. See [PROGRESS.md](PROGRESS.md) and [CONFIG.md](CONFIG.md).
- **Stage 12 (full-screen TUI): implemented** with Textual (`haaarrr/ui/tui/`), default on TTY with `--plain` fallback; see [TUI_PLAN.md](TUI_PLAN.md).
- **Stage 13 (MCP/hooks): implemented** as stdio MCP client + core hook events integrated with tools/permissions/REPL.
- **Stage 14 (evals): implemented as a small harness** (`python -m haaarrr.evals` with isolated tasks, trajectories and JSON results); full Terminal-Bench/SWE-bench Docker subsets remain future work.
- **Stage 15 (server/gateway): not implemented.**

The sections below remain useful as the curriculum/reading guide and explain what each stage teaches. Test names still map to stage IDs.

---

## Stage 0: orientation (an evening)

Read these before writing any code:

- Thorsten Ball, **"How to Build an Agent"**: ampcode.com/how-to-build-an-agent. It's the whole idea in ~400 lines of Go. Read it start to finish.
- Anthropic, **"Building effective agents"**: anthropic.com/engineering/building-effective-agents. It covers when you need an agent and when a workflow is enough.
- Skim **mini-swe-agent**: github.com/SWE-agent/mini-swe-agent. It's a ~100-line agent with one tool (bash) that still scores well on SWE-bench.
- Skim OpenRouter's API overview (openrouter.ai/docs/api/reference/overview) and make a key at openrouter.ai/keys. Put a few dollars of credit on it, or start with a `:free` model.

Read the given files in this order: `haaarrr/types.py` → `haaarrr/providers/provider.py` → `haaarrr/tools/tool.py` → `haaarrr/agent/loop.py`.

## Stage 1: the minimal loop — implemented

| id | file | what |
|----|------|------|
| 1.1a | `haaarrr/cli.py` | `parse_args` |
| 1.2a | `haaarrr/providers/sse.py` | SSE parser (chunk-safe, UTF-8-safe) |
| 1.2b | `haaarrr/providers/openrouter.py` | request body + message mapping (ours → Chat Completions) |
| 1.2c | `haaarrr/providers/openrouter.py` | stream chunks → `StreamEvent`s + final message |
| 1.2d | `haaarrr/providers/openrouter.py` | the `httpx` call |
| 1.3a | `haaarrr/agent/loop.py` | `execute_tool_call` (never throws) |
| 1.3b | `haaarrr/agent/loop.py` | `run_turn` (the loop) |
| 1.4a/b | `haaarrr/agent/system_prompt.py` | your prompt + env section |
| 1.5a–d | `haaarrr/tools/` | path jail, read_file, list_files, bash |
| 1.6 | `haaarrr/ui/repl.py` | the REPL |
| 1.1b | `haaarrr/cli.py` | wire it all together in `main` |

Read first:
- OpenRouter streaming: openrouter.ai/docs/api/reference/streaming (keep-alive comments, mid-stream errors).
- Tool calling: openrouter.ai/docs/guides/features/tool-calling, and the streaming section of platform.openai.com/docs/guides/function-calling (how `tool_calls` arrive in fragments).
- SSE format: MDN, "Using server-sent events", section "Event stream format".

**Done when:** `.venv/bin/python -m haaarrr`, then "create hello.py that prints hi and run it", works end to end.

## Stage 2: a real coding agent — implemented

| id | file | what |
|----|------|------|
| 2.1a | `haaarrr/tools/write_file.py` | read-before-write guard |
| 2.1b | `haaarrr/tools/edit_file.py` | exact-match edit, uniqueness check |
| 2.2 | `haaarrr/tools/grep.py` | ripgrep wrapper (`sudo apt install ripgrep`) |
| 2.3a/b | `haaarrr/tools/truncate.py`, `bash.py` | output caps, timeout, abort |
| 2.4a–d | `haaarrr/permissions.py` | allow / ask / deny rules |
| 2.4e | `haaarrr/ui/repl.py` | the permission prompt |
| 2.5 | `haaarrr/agent/loop.py` | Ctrl-C interrupts |

Read first:
- Anthropic, "Writing effective tools for agents": anthropic.com/engineering/writing-tools-for-agents.
- Aider's edit formats: aider.chat/docs/more/edit-formats.html. It explains why edit formats matter so much.
- opencode's `edit` tool and Codex's `apply_patch`. Compare their approaches with yours.

**Done when:** you can ask it to "add a --verbose flag to this project and update the tests", and it reads, edits, runs the tests and fixes failures. Ctrl-C stops it cleanly.

## Stage 3: providers and cost — implemented

| id | file | what |
|----|------|------|
| 3.1 | `haaarrr/providers/openrouter.py` | prompt caching for Claude models |
| 3.2 | `haaarrr/providers/openrouter.py` | reasoning: request it, stream it, send it back |
| 3.3a–d | `haaarrr/providers/anthropic.py` | *optional:* a second adapter for Anthropic's native Messages format |

Also, without a TODO: show token usage, cache hits (`cache_read_tokens`) and cost (`cost_usd`) per turn in the REPL.

Read first: openrouter.ai/docs/guides/best-practices/prompt-caching and .../reasoning-tokens. For 3.3: docs.claude.com/en/docs/build-with-claude/streaming and .../prompt-caching. Also pi-mono's `packages/ai`, which shows one interface for many providers.

About 3.3: OpenRouter also serves Anthropic's native format at `https://openrouter.ai/api/v1/messages`, so you can build it with the same key (`ANTHROPIC_BASE_URL=https://openrouter.ai/api`, `ANTHROPIC_AUTH_TOKEN=<your OpenRouter key>`). Comparing the two wire formats for the same model is the lesson; it's also good README material. Then add a `--provider` flag.

**Done when:** the second turn of a conversation shows most input tokens as cache reads, the REPL shows what each turn cost, and Claude's reasoning survives across tool calls (watch for errors about missing thinking blocks).

## Stage 4: context management — implemented

| id | file | what |
|----|------|------|
| 4.1a–e | `haaarrr/session/store.py` | JSONL sessions, `-c` / `-r` resume |
| 4.2a–d | `haaarrr/agent/compaction.py` | truncate + summarize old turns |
| 4.3 | `haaarrr/agent/system_prompt.py` | AGENTS.md / CLAUDE.md loading |

Wire-up, without a TODO: call `should_compact` before each turn in the REPL and use `opts.store.append_compaction`.

Read first: Anthropic, "Effective context engineering for AI agents": anthropic.com/engineering/effective-context-engineering-for-ai-agents. Also agents.md, the AGENTS.md convention.

**Done when:** you can quit, run `haaarrr -c`, and keep going. A long session compacts instead of failing.

## Stage 5: modes and safe autonomy — implemented
Two modes (`code`, `chat`), three permission levels (`manual` default, `auto-safe`, `yolo`), a shell-command classifier, and checkpoints so `/undo` can revert any edit. Autonomy is only safe when it is reversible: that is the design lesson.
Read: Claude Code and opencode permission docs; `shlex` in the Python docs.

## Stage 6: interpretability — implemented
Turn tool calls into plain English (`describe_tool_call`, `explain_command`, `summarize_result`), put every decision on one `Tracer` event bus, and draw it with Rich (workflow flowchart, agent tree). Run with `--explain` to narrate each step.
Read: Rich docs (Panel, Tree, Console(record=True)).

## Stage 7: local and API routing — implemented
A `Router` sends cheap steps (titles, summaries, compaction, classification, easy chat) to a local Ollama model and hard work to the API model. `RoutedProvider` escalates to the remote model when the local one errors or emits broken tool JSON. Set `HAAARRR_LOCAL_MODEL` to turn it on.
Read: Ollama's OpenAI-compatibility docs (the adapter is reused with another `base_url`).

## Stage 8: dynamic workflow selection — implemented
Six workflows (direct, prompt chain, routing, parallelization, orchestrator-workers, evaluator-optimizer) and a lightweight selector that picks one, with a reason, falling back to heuristics and then `direct`. Start simple; add structure only when the task needs it.
Read: Anthropic, "Building effective agents" (the source of these patterns).

## Stage 9: agent and subagent spawning — implemented
A spawn policy (depth, concurrency, per-child budget, writer serialization), a `task` tool that runs a child agent with scoped tools, and an `AgentTree`. Every spawn decision is traced with its reason.
Read: opencode and pi-mono subagent code; Anthropic's multi-agent research write-up.

## Stage 10: efficiency — implemented
Measure first (`scripts/benchmark.py`), then fix: parallel read-only tool calls, retry with jittered backoff, mid-turn compaction check, stale-result trimming, read dedupe, and a cost/token budget (`--max-cost`).
Read: Anthropic, "Writing effective tools for agents".

## Stage 11: skills, extraction, conversation — implemented
SKILL.md loader (descriptions in the prompt, bodies on demand via `use_skill` or `/skill`), eleven built-in skills in `haaarrr/skills_builtin/`, and an `extract` tool that validates structured output against a schema.

### Efficiency gaps found in stages 1-4 (what stage 10 fixes)
1. Tool calls in one message ran strictly in order, even reads.
2. No retry on 429/5xx or dropped streams.
3. Compaction only ran between turns, so one long turn could overflow the window.
4. Old tool results, and repeated reads of the same file, were re-sent in full every iteration.
5. No budget: nothing stopped a runaway session.
6. Every step, trivial or hard, used the same expensive model (fixed by stage 7).

### Benchmark (reference solution, `python scripts/benchmark.py`)
| Scenario | Before | After |
|---|---|---|
| 6 slow reads, wall time | 0.30 s | 0.05 s |
| Context chars sent over 12 iterations | 279,398 | 107,661 (-61%) |
| Remote-model steps out of 20 | 20 ($0.20) | 3 ($0.03) |

These come from fixed fixtures, not real models. Your own run is your resume number; say how it was measured.

## Stage 12: a full-screen TUI — implemented (Textual)

Implemented in `haaarrr/ui/tui/` with `textual>=8.0`: clean pruned/throttled streaming markdown transcript, dedicated scrolling Workflow log for tool cards/diffs, workflow steps, notices and thinking, permission modal (`y`/`a`/`n`), multiline composer with history/newline/slash-hint completion, compact status bar, right-sidebar **Files** (collapsible tree with trace markers and tabbed/foldable file viewer with Quick Open, outline, in-file search, wrap/zoom, reload and external open) and **Workflow** log, clickable bottom **Usage** (cost + context) and **Activity** (active tools + agents) widgets with detailed modals including an interactive agent/subagent diagram with hover/click task details, slash commands including `/skills` and `/theme`, `/help` modal, keyboard `/sessions` picker, transcript search/page scroll, responsive layout, dark/light themes, Ctrl-C abort, Ctrl-D quit. Launches by default on a TTY; `--plain` keeps the classic ANSI REPL. See [TUI_PLAN.md](TUI_PLAN.md) and `tests/test_tui.py`.
Future ideas: workflow flow-chart modal/panel, visual skill picker, custom themes, session branching/export and a demo GIF. For inspiration: opencode's TUI, charmbracelet/crush (Go, Bubble Tea), and pi's `pi-tui`.

## Stage 13: MCP and hooks — implemented (stdio + core events)

- **MCP client:** `haaarrr/mcp.py` implements stdio newline-delimited JSON-RPC (`initialize`, `notifications/initialized`, `tools/list`, `tools/call`) and wraps remote tools as `<server>_<tool>`. Configure with `--mcp-config` / `HAAARRR_MCP_CONFIG`.
- **Hooks:** `haaarrr/hooks.py` runs shell-command hooks for `PreToolUse`, `PostToolUse`, `PermissionRequest`, `PreCompact`, `PostCompact`, `SessionStart`, `SessionEnd`, `UserPromptSubmit`, `Stop`; supports JSON decisions, input rewriting, matcher regexes, timeouts, fail-closed non-zero exits, and chains into loop/permission/REPL flows.
- **Future:** HTTP/SSE MCP transports, OAuth, MCP resources/prompts, more hook events.

## Stage 14: evals — small harness implemented; large benchmark runs future

- `haaarrr/evals.py` + `python -m haaarrr.evals` run isolated built-in tasks (`read_and_answer`, `create_script`, `fix_bug`, `edit_readme`) with pass/fail verifiers, token/cost/timing summaries, JSON results and per-task JSONL trajectories.
- CLI `--trajectory <path>` logs messages/events/tool calls/results; `-p --json` is stable and includes usage/cache/cost/iterations/session ID.
- **Future:** run **Terminal-Bench** (tbench.ai) or **SWE-bench Lite / Verified** (swebench.com) subsets in Docker, compare prompt/tool changes across runs, and publish a reproducible resume number. `mini-swe-agent` is the reference harness.

## Stage 15: server mode / gateway — not implemented

- Split the agent into a server (HTTP + SSE event stream) and clients (TUI, web), the way opencode does.
- Or put a chat gateway in front of it (Telegram/Discord/Slack bot) the way OpenClaw does.

---

## Reading list

**Articles / essays**
- Thorsten Ball: "How to Build an Agent" (ampcode.com/how-to-build-an-agent)
- Anthropic Engineering: "Building effective agents", "Effective context engineering for AI agents", "Writing effective tools for agents"
- Mario Zechner: "What I learned building an opinionated and minimal coding agent" (mariozechner.at), on pi's design
- Dex Horthy: "12-Factor Agents" (github.com/humanlayer/12-factor-agents)
- Geoffrey Huntley: "How to build a coding agent" (ghuntley.com/agent)

**Codebases to read** (in rough order of size)
- SWE-agent/mini-swe-agent: the smallest serious agent
- badlogic/pi-mono: a minimal TS agent with a clean provider layer
- sst/opencode: a full-featured TS harness with a client/server split
- openclaw/openclaw: an agent behind chat gateways
- openai/codex: Rust, with sandboxing and `apply_patch`
- google-gemini/gemini-cli: TS, with a large tool set
- charmbracelet/crush: Go, a polished TUI
- Aider-AI/aider: Python, with repo maps and edit formats

**Videos**
- Barry Zhang (Anthropic): "How We Build Effective Agents", AI Engineer Summit
- Dex Horthy: "12-Factor Agents", AI Engineer
- Boris Cherny: talks on Claude Code's design
- Andrej Karpathy: "Intro to Large Language Models" (background on how models work)

**Docs**
- OpenRouter: API reference, streaming, tool calling, prompt caching, reasoning tokens (openrouter.ai/docs)
- Anthropic Messages API, Streaming, Tool use, Prompt caching (docs.claude.com), for stage 3.3
- OpenAI Chat Completions + function calling (platform.openai.com/docs): the format OpenRouter speaks
- Model Context Protocol spec (modelcontextprotocol.io)
- SWE-bench (swebench.com), Terminal-Bench (tbench.ai)

## Notes

- **SDK vs raw HTTP.** We use `httpx` and hand-parse SSE so you learn the wire format. In production you'd use an SDK (OpenRouter works with the `openai` package by changing its base URL, or with their own SDK), which handles streaming, retries and tool-call assembly. Compare the hand-written fragment assembly with how pi/opencode or an SDK does it.
- **Which model?** Tool use quality varies a lot between models. Develop against a strong one (the default, `anthropic/claude-sonnet-5.5`) so bugs are yours and not the model's. Then try cheaper or free ones and see where they break: that comparison is good stage-7 material.
- **Server-side features.** The API also offers server-side context management (compaction / context editing) and server tools (web search, code execution). Build your own versions first, then read about the hosted ones and write up the trade-offs. That write-up makes good README material.
