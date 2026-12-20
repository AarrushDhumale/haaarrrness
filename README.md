# haaarrr

A small coding agent for the terminal, built from scratch in Python.

This repo is a hands-on way to learn how AI coding agents work. You start with a tiny agent loop and grow it, stage by stage, into a harness with tools, permissions, undo checkpoints, context compaction, local-model routing, workflows, subagents and skills. Every piece is small and typed, and every exercise comes with hints and tests that run offline.

> **Where things stand:** Stages 1–9 are implemented, plus the high-priority extensions: token-budget compaction, persistent permission rules/policies/approvals, optional OS shell sandboxing (`bwrap`/Docker/Podman), git checkpoints and worktrees, MCP stdio tools, hooks, the eval/trajectory harness, a lightweight repo map/symbol search, and multimodal image/document attachments. **268 of 298 tests pass**; the remaining failures are the Stages 10–11 scaffold exercises and integration checks. See [docs/PROGRESS.md](docs/PROGRESS.md) for the exact state.

## What you end up with

An agent you can talk to in your terminal:

```bash
python -m haaarrr
> find why the truncation test is failing and fix it
```

Under the hood it:

- streams replies from an LLM over plain HTTP (OpenRouter, or a local Ollama model)
- reads, searches, writes and edits files, and runs shell commands
- asks before doing anything risky, and can undo edits
- remembers conversations, compacts long ones, and keeps its context tidy
- explains what it is doing in plain English
- picks a workflow or spins up a helper agent when a task calls for it

There is no agent framework in the middle — just a few thousand lines of Python you can read end to end.

## How it fits together

```
   You
    │
    ▼
 CLI / REPL  ──►  agent loop  ──►  model provider  ──►  LLM API
                        │                 │
                        │                 └── streams text and tool calls
                        ▼
                     tools  ──►  read / search / edit / write / bash
                        │
                        ▼
            permissions · checkpoints · context
```

The **loop** sends the conversation and the available tools to a model. When the model asks for a tool, the loop runs it, adds the result back to the conversation and asks again — until the model answers without needing another tool. Everything else (permissions, undo, compaction, routing, workflows) hangs off that core.

For the detailed pipeline, contracts and module map, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Getting started

Requires Python 3.11+, git, and optionally ripgrep (`sudo apt install ripgrep`) for the search tool.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env      # then add OPENROUTER_API_KEY from openrouter.ai/keys
```

Then:

```bash
# Run the whole suite (currently 259 passing, 39 waiting on Stages 9–11 stubs)
.venv/bin/pytest -q

# Run one exercise's tests
.venv/bin/pytest -k "1_2a"

# Type-check
.venv/bin/mypy haaarrr tests

# Try the CLI
.venv/bin/python -m haaarrr --help
.venv/bin/python -m haaarrr -p "explain what scripts/benchmark.py does"
.venv/bin/python -m haaarrr
```

The tests for stages 1–2 use recorded streams and fake providers, so they run offline — no API key or credits needed while you work through them. A key is only needed for live model calls.

## How to work through it

1. Open [docs/ROADMAP.md](docs/ROADMAP.md) and pick the next unfinished step, for example `3.1`.
2. Open the file and read the `HINT` / `GOTCHA` / `READ` comments. Hints get more specific further down; stop reading once you have the idea.
3. Implement it and run its tests: `.venv/bin/pytest -k "3_1"`.
4. Repeat. `grep -rn "TODO(" haaarrr` lists everything still to do.

The tests are the specification: each is named after its step and uses fixtures and fake providers, so the feedback is immediate and deterministic.

## What is in the project

- **Agent loop** — streaming responses, tool calls, stopping rules, interrupts
- **Providers** — hand-written SSE parsing, OpenRouter and Anthropic adapters, retries
- **Tools** — reading, listing, searching, writing and editing files, plus bash
- **Safety** — a path jail, permission rules and levels, command classification, undo checkpoints
- **Context** — JSONL sessions, resume, compaction, stale-result trimming, cost budgets
- **Control** — chat/code modes, local-vs-remote routing, six workflows, subagents, 11 built-in skills

The stage-by-stage breakdown, test counts and current status live in [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/PROGRESS.md](docs/PROGRESS.md).

## Documentation

| Doc | What it covers |
|---|---|
| [docs/ROADMAP.md](docs/ROADMAP.md) | All 11 stages, what each teaches, and the reading list |
| [docs/PROGRESS.md](docs/PROGRESS.md) | What is implemented right now and what comes next |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Internal design: pipeline, protocols, module map, stage subsystems |
| [docs/DESIGN.md](docs/DESIGN.md) | Why the harness is built this way: edit format, permissions, compaction, routing |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | How the efficiency work is measured and the reference numbers |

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
