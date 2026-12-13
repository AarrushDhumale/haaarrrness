# haaarrr roadmap

Each stage lists what to read first, the `TODO(x.y)` ids to fill in, and a "done when" check.
Find what's left with `bun run todo` or `grep -rn "TODO(2\." src`.
Run one step's tests with `bun test -t "2.1"`.

Work in order. Stages 1–4 are scaffolded. When you reach stages 5–8, ask for their scaffolds.

---

## Stage 0: orientation (an evening)

Read these before writing any code:

- Thorsten Ball, **"How to Build an Agent"**: ampcode.com/how-to-build-an-agent. It's the whole idea in ~400 lines of Go. Read it start to finish.
- Anthropic, **"Building effective agents"**: anthropic.com/engineering/building-effective-agents. It covers when you need an agent and when a workflow is enough.
- Skim **mini-swe-agent**: github.com/SWE-agent/mini-swe-agent. It's a ~100-line agent with one tool (bash) that still scores well on SWE-bench.
- Skim OpenRouter's API overview (openrouter.ai/docs/api/reference/overview) and make a key at openrouter.ai/keys. Put a few dollars of credit on it, or start with a `:free` model.

Read the given files in this order: `src/types.ts` → `src/providers/provider.ts` → `src/tools/tool.ts` → `src/agent/loop.ts`.

## Stage 1: the minimal loop

| id | file | what |
|----|------|------|
| 1.1a | `src/cli.ts` | `parseArgs` |
| 1.2a | `src/providers/sse.ts` | SSE parser (chunk-safe, UTF-8-safe) |
| 1.2b | `src/providers/openrouter.ts` | request body + message mapping (ours → Chat Completions) |
| 1.2c | `src/providers/openrouter.ts` | stream chunks → `StreamEvent`s + final message |
| 1.2d | `src/providers/openrouter.ts` | the `fetch` call |
| 1.3a | `src/agent/loop.ts` | `executeToolCall` (never throws) |
| 1.3b | `src/agent/loop.ts` | `runTurn` (the loop) |
| 1.4a/b | `src/agent/system-prompt.ts` | your prompt + env section |
| 1.5a–d | `src/tools/` | path jail, read_file, list_files, bash |
| 1.6 | `src/ui/repl.ts` | the REPL |
| 1.1b | `src/cli.ts` | wire it all together in `main` |

Read first:
- OpenRouter streaming: openrouter.ai/docs/api/reference/streaming (keep-alive comments, mid-stream errors).
- Tool calling: openrouter.ai/docs/guides/features/tool-calling, and the streaming section of platform.openai.com/docs/guides/function-calling (how `tool_calls` arrive in fragments).
- SSE format: MDN, "Using server-sent events", section "Event stream format".

**Done when:** `bun run dev`, then "create hello.py that prints hi and run it", works end to end.

## Stage 2: a real coding agent

| id | file | what |
|----|------|------|
| 2.1a | `src/tools/write-file.ts` | read-before-write guard |
| 2.1b | `src/tools/edit-file.ts` | exact-match edit, uniqueness check |
| 2.2 | `src/tools/grep.ts` | ripgrep wrapper (`sudo apt install ripgrep`) |
| 2.3a/b | `src/tools/truncate.ts`, `bash.ts` | output caps, timeout, abort |
| 2.4a–d | `src/permissions.ts` | allow / ask / deny rules |
| 2.4e | `src/ui/repl.ts` | the permission prompt |
| 2.5 | `src/agent/loop.ts` | Ctrl-C interrupts |

Read first:
- Anthropic, "Writing effective tools for agents": anthropic.com/engineering/writing-tools-for-agents.
- Aider's edit formats: aider.chat/docs/more/edit-formats.html. It explains why edit formats matter so much.
- opencode's `edit` tool and Codex's `apply_patch`. Compare their approaches with yours.

**Done when:** you can ask it to "add a --verbose flag to this project and update the tests", and it reads, edits, runs the tests and fixes failures. Ctrl-C stops it cleanly.

## Stage 3: providers and cost

| id | file | what |
|----|------|------|
| 3.1 | `src/providers/openrouter.ts` | prompt caching for Claude models |
| 3.2 | `src/providers/openrouter.ts` | reasoning: request it, stream it, send it back |
| 3.3a–d | `src/providers/anthropic.ts` | *optional:* a second adapter for Anthropic's native Messages format |

Also, without a TODO: show token usage, cache hits (`cacheReadTokens`) and cost (`costUsd`) per turn in the REPL.

Read first: openrouter.ai/docs/guides/best-practices/prompt-caching and .../reasoning-tokens. For 3.3: docs.claude.com/en/docs/build-with-claude/streaming and .../prompt-caching. Also pi-mono's `packages/ai`, which shows one interface for many providers.

About 3.3: OpenRouter also serves Anthropic's native format at `https://openrouter.ai/api/v1/messages`, so you can build it with the same key (`ANTHROPIC_BASE_URL=https://openrouter.ai/api`, `ANTHROPIC_AUTH_TOKEN=<your OpenRouter key>`). Comparing the two wire formats for the same model is the lesson; it's also good README material. Then add a `--provider` flag.

**Done when:** the second turn of a conversation shows most input tokens as cache reads, the REPL shows what each turn cost, and Claude's reasoning survives across tool calls (watch for errors about missing thinking blocks).

## Stage 4: context management

| id | file | what |
|----|------|------|
| 4.1a–e | `src/session/store.ts` | JSONL sessions, `-c` / `-r` resume |
| 4.2a–d | `src/agent/compaction.ts` | truncate + summarize old turns |
| 4.3 | `src/agent/system-prompt.ts` | AGENTS.md / CLAUDE.md loading |

Wire-up, without a TODO: call `shouldCompact` before each turn in the REPL and use `onCompact`.

Read first: Anthropic, "Effective context engineering for AI agents": anthropic.com/engineering/effective-context-engineering-for-ai-agents. Also agents.md, the AGENTS.md convention.

**Done when:** you can quit, run `haaarrr -c`, and keep going. A long session compacts instead of failing.

## Stage 5: a proper TUI (scaffold on request)

Use Ink (React for the terminal), or keep the readline UI and add streaming markdown rendering. Build a diff view for edits and a status line with model, tokens and cost.
For inspiration: opencode's TUI, charmbracelet/crush (Go, Bubble Tea), and pi's `pi-tui`.

## Stage 6: extensibility (scaffold on request)

- **MCP client**: modelcontextprotocol.io/specification. Start with the stdio transport, `tools/list` and `tools/call`.
- **Skills**: folders with a `SKILL.md`, whose descriptions go into the prompt and whose bodies load on demand.
- **Hooks**: user scripts that run before or after tool calls (Claude Code's hooks docs are a good model).
- **Sub-agents**: a `task` tool that runs `runTurn` with a fresh history and a narrower tool set, then returns the final text.

## Stage 7: evals (scaffold on request)

This is what makes the project stand out on a resume: numbers.
- Make `-p --json` rock solid, then run on **Terminal-Bench** (tbench.ai) or **SWE-bench Lite / Verified** (swebench.com) subsets.
- Track pass rate, tokens and cost per task, and compare prompt or tool changes against each other.
- Look at mini-swe-agent's harness for running SWE-bench in Docker.

## Stage 8: server mode / gateway (scaffold on request)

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

- **SDK vs raw HTTP.** We use `fetch` and hand-parse SSE so you learn the wire format. In production you'd use an SDK (OpenRouter works with the `openai` package by changing its base URL, or with their own SDK), which handles streaming, retries and tool-call assembly. Once stage 1 works, read how one of them assembles streamed tool calls and compare it with yours.
- **Which model?** Tool use quality varies a lot between models. Develop against a strong one (the default, `anthropic/claude-sonnet-5.5`) so bugs are yours and not the model's. Then try cheaper or free ones and see where they break: that comparison is good stage-7 material.
- **Server-side features.** The API also offers server-side context management (compaction / context editing) and server tools (web search, code execution). Build your own versions first, then read about the hosted ones and write up the trade-offs. That write-up makes good README material.
