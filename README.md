# haaarrr

A small coding agent for the terminal, built from scratch to learn how harnesses like opencode, pi and Claude Code actually work.

**3,400 lines of typed Python, 255 tests, no agent SDK.** Streaming loop, file and shell tools, a permission model, context compaction, local/API routing, dynamic workflows, subagents, and 11 built-in skills — every piece small enough to read end to end.

> **Status: teaching template.** The tests, fixtures and wiring are complete; the 102 core functions raise `NotImplementedError("TODO(x.y)")` until you implement them, stage by stage. See [docs/ROADMAP.md](docs/ROADMAP.md) for the order and [docs/PROGRESS.md](docs/PROGRESS.md) for what is currently implemented. A TypeScript/Bun mirror of stages 1–4 lives in [`ts/`](ts/). A reference implementation is kept private so the exercises stay exercises.

## Why this exists

Agent harnesses are where most of the interesting engineering happens, and most of them are too large to read. haaarrr is the opposite: one small component per stage, each with a short reading list, graded hints, and a test that tells you when you got it right. You end up with a working agent and a mental model of every layer in it.

The whole thing speaks **OpenAI-style Chat Completions over raw SSE** to [OpenRouter](https://openrouter.ai), so it runs against any model there (or against [Ollama](https://ollama.com) locally) with no vendor SDK in the middle.

## What's in the box

- **Streaming agent loop** — hand-rolled SSE parsing, incremental tool-call assembly, mid-stream errors, `Ctrl-C` that stops cleanly.
- **Providers** — OpenRouter adapter, optional native Anthropic Messages adapter, prompt caching, reasoning tokens, retry with jittered backoff.
- **Tools** — `read_file`, `list_files`, `grep`, `write_file`, `edit_file`, `bash`, plus `use_skill`, `extract` and `task`.
- **Safety** — a path jail for every file tool, a shell-command classifier, three permission levels (`manual`, `auto-safe`, `yolo`), and edit checkpoints so `/undo` can revert any change.
- **Context** — JSONL sessions with `-c` / `-r` resume, truncate-then-summarize compaction (including mid-turn), stale-result trimming, repeated-read dedupe, and `AGENTS.md` loading.
- **Control** — `code` and `chat` modes, local-vs-remote routing with escalation, six workflows (direct, prompt chain, routing, parallelization, orchestrator-workers, evaluator-optimizer) and a selector that picks one with a stated reason.
- **Agency** — a spawn policy (depth, concurrency, per-child budget), a `task` tool with scoped tools, and an agent tree.
- **Interpretability** — one `Tracer` event bus, plain-English tool descriptions, Rich flowcharts and live agent trees, `--explain` narration.
- **Efficiency** — parallel read-only tool calls, benchmark counters, `--max-cost` budget.
- **Skills** — `SKILL.md` loader (built-ins, `~/.haaarrr/skills`, `.haaarrr/skills`), descriptions in the prompt, bodies loaded on demand.

## Architecture

```
┌───────────────────────── CLI and REPL ──────────────────────────┐
│  cli.py   ui/repl.py   ui/commands.py   ui/flow.py               │
└──────────────┬──────────────────────────────────────────────────┘
               │
       ┌───────▼────────┐  task shape   ┌──────────────────────┐
       │ workflow       │──────────────►│ 6 workflows          │
       │ selector       │               │ workflows/patterns.py│
       └───────┬────────┘               └──────────┬───────────┘
               │                                   │
       ┌───────▼───────────────────────────────────▼───────────┐
       │                agent loop  (agent/loop.py)            │
       │      stream → tool calls → results → stream → …       │
       └──┬──────────────────┬──────────────────────┬──────────┘
          │                  │                      │
 ┌────────▼─────────┐ ┌──────▼──────────┐  ┌────────▼──────────┐
 │ providers/       │ │ tools/          │  │ context MANAGEMENT │
 │ sse, openrouter, │ │ read, list,     │  │ compaction, JSONL  │
 │ anthropic, retry │ │ grep, write,    │  │ sessions, AGENTS.md│
 └────────┬─────────┘ │ edit, bash      │  └────────────────────┘
          │           └──────┬──────────┘
   ┌──────▼──────┐    ┌──────▼───────────┐
   │ local Ollama│    │ permissions +    │
   │ or remote   │    │ checkpoints      │
   └─────────────┘    └──────────────────┘
```

`haaarrr/app.py` is the wiring diagram in code: it assembles modes, the permission gate, checkpoints, the router, skills, the subagent runner and the tracer into one stack.

## Quickstart

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env            # add OPENROUTER_API_KEY
sudo apt install ripgrep        # for the grep tool

.venv/bin/pytest                # 255 tests; fails with TODO errors until you implement
.venv/bin/mypy haaarrr tests    # strict
.venv/bin/python -m haaarrr     # the REPL
```

Stages 1–2 use recorded SSE fixtures, so **no API key or credits are needed** until `1.1b`, where you wire `main()` and talk to a real model.

```bash
.venv/bin/python -m haaarrr -p "create hello.py that prints hi and run it"
.venv/bin/python -m haaarrr -p "fix the failing test" --json
.venv/bin/python -m haaarrr -c                 # resume the last session
.venv/bin/python -m haaarrr --mode chat        # read-only tools, conversation prompt
.venv/bin/python -m haaarrr --permissions auto-safe --explain
.venv/bin/python -m haaarrr --workflow evaluator_optimizer
```

Slash commands: `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`.

## How the exercises work

1. Pick the next unchecked id in [docs/ROADMAP.md](docs/ROADMAP.md) — for example `1.2a`.
2. Open the file, read the `HINT` / `GOTCHA` / `READ` comments. Hints get more specific further down; stop reading once you have it.
3. Run that step's tests: `.venv/bin/pytest -k "1_2a"`.
4. Repeat. `grep -rn "TODO(" haaarrr` lists everything left.

The tests are the specification: they are fully written, named by TODO id, and use fixtures and fake providers, so they run offline and deterministically.

| Stage | What you build | Tests |
|---|---|---|
| 1. Minimal loop | argument parsing, SSE, OpenRouter adapter, tool execution, the loop, REPL | 74 |
| 2. Coding agent | write/edit guards, grep, output caps, permission rules, interrupts | 37 |
| 3. Providers and cost | prompt caching, reasoning, native Anthropic adapter | 23 |
| 4. Context | JSONL sessions, compaction, `AGENTS.md` | 19 |
| 5. Modes and autonomy | code/chat modes, command classifier, permission levels, checkpoints | 25 |
| 6. Interpretability | plain-English explanations, tracer bus, Rich diagrams | 13 |
| 7. Routing | local Ollama tier, task classification, escalation | 8 |
| 8. Workflows | six workflow patterns, model selector, heuristics | 15 |
| 9. Subagents | spawn policy, `task` tool, agent tree | 11 |
| 10. Efficiency | parallel reads, retries, dedupe, trimming, budget | 13 |
| 11. Skills | `SKILL.md` loader, 11 built-in skills, schema-validated extraction | 12 |
| Integration | `tests/test_app.py` wires stages 5–11 together | 5 |

## Benchmark

Measured with `python scripts/benchmark.py` on a complete implementation, using fixed fixtures rather than a live model:

| Scenario | Before | After |
|---|---|---|
| 6 slow reads, wall time | 0.30 s | 0.05 s |
| Context sent over 12 iterations | 279,398 chars | 107,661 chars (−61%) |
| Remote-model steps out of 20 | 20 ($0.20) | 3 ($0.03) |

The harness measures itself: `CountingProvider` wraps any provider and records requests, tokens and characters, so a prompt or tool change can be compared against the baseline instead of argued about.

## Design decisions

**Raw HTTP instead of an SDK.** You parse SSE, assemble fragmented `tool_calls`, and handle keep-alives and mid-stream errors yourself. It is more code than `pip install openai`, and it is the only way to actually understand the wire format. The retry layer and the second provider adapter then make sense rather than being boilerplate.

**Exact-match edits, not patches.** `edit_file` replaces one unique string and refuses ambiguous matches; `write_file` refuses to overwrite a file the agent has not read. Both are cheap to check and easy to reason about, at the cost of more round trips than an `apply_patch`-style format. Aider's edit-format write-up is the best comparison.

**Autonomy is only safe when it is reversible.** Permission levels decide *whether* a call runs; checkpoints decide whether you can take it back. `auto-safe` auto-allows edits to files already read and shell commands classified as read-only, and everything else still asks. `/undo` restores the last snapshot.

**Truncate, then summarize.** Old tool results are shortened before any model call, and compaction only kicks in near the window limit — including mid-turn, so one long tool-heavy turn cannot overflow the context.

**Local first, escalate on failure.** Cheap steps (titles, summaries, compaction, classification) go to a local Ollama model; multi-file edits and debugging stay remote. The routed provider escalates when the local model errors or emits broken tool JSON, and records usage per tier.

## Project layout

```
haaarrr/
  cli.py, __main__.py        entry point, argument parsing            (1.1)
  types.py, config.py        messages, usage, env → config            (given)
  providers/                 SSE, OpenRouter, Anthropic, retry        (1.2, 3.x, 10.3)
  agent/                     loop, system prompt, compaction, parallel (1.3–1.4, 4.x, 10.x)
  tools/                     file, shell, grep, extract + registry    (1.5, 2.x, 11.3)
  permissions.py, safety.py  rules, levels, command classification    (2.4, 5.2–5.3)
  checkpoints.py             snapshots and /undo                      (5.4)
  session/store.py           JSONL sessions                           (4.1)
  routing.py                 local/remote tiers and escalation        (7.x)
  workflows/                 six patterns, base protocol, selector    (8.x)
  agents/                    spawn policy, scoped subagents, tree     (9.x)
  explain.py, trace.py       narration and the event bus             (6.x)
  ui/                        REPL, slash commands, Rich flow/tree    (1.6, 6.4)
  skills.py                  SKILL.md loader                          (11.1)
  skills_builtin/            11 skills (fix-bug, code-review, tutor…) (11.2)
  app.py                     wires stages 5–11 together              (given)
ts/                          the same template in TypeScript/Bun     (stages 1–4)
scripts/benchmark.py         before/after table                      (10.1)
tests/                       one file per area, named by TODO id
```

## Roadmap

Stages 1–11 are scaffolded. [docs/ROADMAP.md](docs/ROADMAP.md) also plans:

- **12.** a full-screen TUI (Textual, or streaming Markdown in the REPL)
- **13.** an MCP client and hooks
- **14.** evals on Terminal-Bench / SWE-bench Lite subsets — pass rate, tokens, cost per task
- **15.** server mode: HTTP + SSE, with the TUI as one client

## Reading

- Thorsten Ball, [How to Build an Agent](https://ampcode.com/how-to-build-an-agent)
- Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) and [Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- Aider, [Edit formats](https://aider.chat/docs/more/edit-formats.html)
- [12-Factor Agents](https://github.com/humanlayer/12-factor-agents)
- OpenRouter docs: [streaming](https://openrouter.ai/docs/api/reference/streaming), [tool calling](https://openrouter.ai/docs/guides/features/tool-calling), [prompt caching](https://openrouter.ai/docs/guides/best-practices/prompt-caching)
- Ollama's [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)

The full list is in [docs/ROADMAP.md](docs/ROADMAP.md).

## License

Not set yet.
