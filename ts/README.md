# haaarrr

A small coding agent for the terminal, built from scratch to learn how harnesses like opencode, pi, OpenClaw and Claude Code work.
It has a streaming agent loop, file/shell/search tools, permissions, sessions and context compaction.

> **Status:** template. Every function you implement throws `TODO(x.y)` until you fill it in. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Languages and tools

| What | Language / tool |
|------|-----------------|
| All harness code | **TypeScript** (strict) on the **Bun** runtime (no build step; Bun also runs the tests) |
| What the agent's `bash` tool runs | **Bash** |
| Config and session storage | **JSON / JSONL** |
| Docs and project instructions (`AGENTS.md`) | **Markdown** |
| Model API | **OpenRouter** (OpenAI-style Chat Completions) over raw `fetch` + SSE (no SDK, on purpose). Any model on OpenRouter; also Ollama or any OpenAI-compatible server |

## Setup

```bash
curl -fsSL https://bun.sh/install | bash   # install Bun
sudo apt install ripgrep                   # for the grep tool (stage 2)
bun install
cp .env.example .env                       # then fill in OPENROUTER_API_KEY
```

Auth: create a key at openrouter.ai/keys and put `OPENROUTER_API_KEY=...` in `.env`. The default model is `anthropic/claude-sonnet-5.5`; change it with `HAAARRR_MODEL` or `-m <slug>`. Any model at openrouter.ai/models?supported_parameters=tools works.

## The workflow

1. Pick the next id in [docs/ROADMAP.md](docs/ROADMAP.md), e.g. `1.2a`.
2. Open the file and read the `HINT` / `GOTCHA` / `READ` comments. Hints get more specific further down; stop reading once you've got it.
3. Run its tests: `bun test -t "1.2a"`.
4. Repeat. `bun run todo` lists everything left.

```bash
bun test                 # everything (fails with TODO errors until you implement things)
bun test -t "1."         # one stage
bun run typecheck        # tsc --noEmit
bun run dev              # the REPL (after stage 1)
bun run dev -p "task"    # headless
```

Tests are fully written and use recorded streams in `tests/fixtures/`, so you don't need an API key (or credits) until `1.1b`.

## Progress

- [ ] **Stage 1, minimal loop:** 1.1a, 1.2a, 1.2b, 1.2c, 1.2d, 1.3a, 1.3b, 1.4a, 1.4b, 1.5a, 1.5b, 1.5c, 1.5d, 1.6, 1.1b
- [ ] **Stage 2, coding agent:** 2.1a, 2.1b, 2.2, 2.3a, 2.3b, 2.4a–e, 2.5
- [ ] **Stage 3, providers:** 3.1, 3.2, 3.3a–d (optional)
- [ ] **Stage 4, context:** 4.1a–e, 4.2a–d, 4.3
- [ ] Stage 5, TUI · Stage 6, MCP / skills / hooks / sub-agents · Stage 7, evals · Stage 8, server / gateway

## Layout

```
src/
  index.ts, cli.ts          entry + arg parsing + wiring
  types.ts                  messages, content blocks, usage        (given)
  config.ts                 env → config                           (given)
  providers/                SSE parser, OpenRouter adapter (+ optional Anthropic one)
  agent/                    loop, system prompt, compaction
  tools/                    read/list/write/edit/bash/grep + registry
  permissions.ts            allow / ask / deny rules
  session/store.ts          JSONL sessions
  ui/repl.ts                readline REPL
tests/                      one test file per area, named by TODO id
```

## Making it resume-worthy

- Finish stages 1–4 and keep the code clean. A small, readable harness beats a big, messy one.
- Add numbers in stage 7: pass rate on a Terminal-Bench or SWE-bench Lite subset, plus cost per task, and how a prompt or tool change moved them.
- Write up 2–3 design decisions (edit format, permission model, compaction strategy) with what you tried and what you measured.
- Record a short demo GIF of it fixing a real bug.
