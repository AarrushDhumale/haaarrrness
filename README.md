# haaarrr

A small coding agent for the terminal, built from scratch to learn how harnesses like opencode, pi, OpenClaw and Claude Code work.
It has a streaming agent loop, file/shell/search tools, permissions, sessions and context compaction.

> **Status:** template. Every function you implement raises `NotImplementedError("TODO(x.y)")` until you fill it in. See [docs/ROADMAP.md](docs/ROADMAP.md).
> A TypeScript/Bun version of the same template is kept in [`ts/`](ts/).

## Languages and tools

| What | Language / tool |
|------|-----------------|
| All harness code | **Python 3.11+** (fully type-hinted, checked with `mypy --strict`) |
| HTTP + streaming | `httpx` (async). No model SDK, on purpose |
| Tests | `pytest` + `pytest-asyncio` |
| What the agent's `bash` tool runs | **Bash** |
| Config and session storage | **JSON / JSONL** |
| Docs and project instructions (`AGENTS.md`) | **Markdown** |
| Model API | **OpenRouter** (OpenAI-style Chat Completions) over raw SSE. Any model on OpenRouter; also Ollama or any OpenAI-compatible server |

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
sudo apt install ripgrep          # for the grep tool (stage 2)
cp .env.example .env              # then fill in OPENROUTER_API_KEY
```

Auth: create a key at openrouter.ai/keys and put `OPENROUTER_API_KEY=...` in `.env`. The default model is `anthropic/claude-sonnet-5.5`; change it with `HAAARRR_MODEL` or `-m <slug>`. Any model at openrouter.ai/models?supported_parameters=tools works.

## The workflow

1. Pick the next id in [docs/ROADMAP.md](docs/ROADMAP.md), e.g. `1.2a`.
2. Open the file and read the `HINT` / `GOTCHA` / `READ` comments. Hints get more specific further down; stop reading once you've got it.
3. Run its tests: `.venv/bin/pytest -k "1_2a"`.
4. Repeat. `grep -rn "TODO(" haaarrr` lists everything left.

```bash
.venv/bin/pytest                      # everything (fails with TODO errors until you implement things)
.venv/bin/pytest -k "test_1_"         # one stage
.venv/bin/mypy haaarrr tests          # typecheck (run from the project root)
.venv/bin/python -m haaarrr           # the REPL (after stage 1)
.venv/bin/python -m haaarrr -p "task" # headless
```

Tests are fully written and use recorded streams in `tests/fixtures/`, so you don't need an API key (or credits) until `1.1b`.

## Progress

- [ ] **Stage 1, minimal loop:** 1.1a, 1.2a, 1.2b, 1.2c, 1.2d, 1.3a, 1.3b, 1.4a, 1.4b, 1.5a, 1.5b, 1.5c, 1.5d, 1.6, 1.1b
- [ ] **Stage 2, coding agent:** 2.1a, 2.1b, 2.2, 2.3a, 2.3b, 2.4a–e, 2.5
- [ ] **Stage 3, providers:** 3.1, 3.2, 3.3a–d (optional)
- [ ] **Stage 4, context:** 4.1a–e, 4.2a–d, 4.3
- [ ] **Stage 5, modes and safe autonomy:** 5.1a, 5.1b, 5.1d, 5.2a–c, 5.3a–c, 5.4a–d
- [ ] **Stage 6, interpretability:** 6.1a–b, 6.2, 6.3a–c, 6.4a–b
- [ ] **Stage 7, local/API routing:** 7.1, 7.2a–b, 7.3a–b
- [ ] **Stage 8, workflows:** 8.1a–f, 8.2a–c, 8.3
- [ ] **Stage 9, subagents:** 9.1a–b, 9.2a–b, 9.3a–b
- [ ] **Stage 10, efficiency:** 10.1a–b, 10.2a–b, 10.3a–c, 10.4a–c, 10.5a–c
- [ ] **Stage 11, skills and extraction:** 11.1a–e, 11.3a–b
- [ ] Later: full-screen TUI, MCP and hooks, evals, server (see docs/ROADMAP.md stages 12-15)

`haaarrr/app.py` (given) wires stages 5-11 together; `scripts/benchmark.py` (given) prints the stage 10 before/after table. New flags: `--mode code|chat`, `--permissions manual|auto-safe|yolo`, `--explain`, `--max-cost <usd>`, `--workflow <name>`. Slash commands: `/mode`, `/permissions`, `/undo`, `/skill`, `/workflow`.

## Layout

```
haaarrr/
  __main__.py, cli.py       entry + arg parsing + wiring
  types.py                  messages, content blocks, usage        (given)
  config.py                 env → config                           (given)
  providers/                SSE parser, OpenRouter adapter (+ optional Anthropic one)
  agent/                    loop, system prompt, compaction
  tools/                    read/list/write/edit/bash/grep + registry
  permissions.py            allow / ask / deny rules
  session/store.py          JSONL sessions
  ui/repl.py, commands.py, flow.py   REPL, slash commands, Rich flowchart/tree
  app.py                    wires stages 5-11 (given)
  modes, safety, checkpoints, explain, trace, routing, budget, bench, skills .py
  workflows/, agents/       workflow selector + six workflows, subagent spawning
  skills_builtin/           11 built-in SKILL.md files
tests/                      one test file per area, named by TODO id
ts/                         the same template in TypeScript/Bun
```

## Making it resume-worthy

- Finish stages 1–4 (then 5–11 for the routing, workflow and subagent story) and keep the code clean. A small, readable harness beats a big, messy one.
- Add numbers in stage 7: pass rate on a Terminal-Bench or SWE-bench Lite subset, plus cost per task, and how a prompt or tool change moved them.
- Write up 2–3 design decisions (edit format, permission model, compaction strategy) with what you tried and what you measured.
- Record a short demo GIF of it fixing a real bug.
