# Architecture

This is the deep-dive companion to the README. It describes how haaarrr is put together: the request pipeline, the contracts between layers, the module map, and the design of each stage. Stages 1–9 are implemented, along with the high-priority extension set (sandboxing, git checkpoints/worktrees, hooks, MCP, evals/trajectories, repo map/symbol search, multimodal attachments); stages 10–11 are scaffolded with typed stubs, hints and tests. For what is currently green, see [PROGRESS.md](PROGRESS.md).

## Mental model

A harness is a simple loop plus a lot of careful boundaries:

```
user input
   │
   ▼
CLI / REPL ──► agent loop ──► provider adapter ──► LLM API
                   │                ▲
                   │                └── text, reasoning, tool-call deltas
                   ▼
                tools ──► file, search, shell
                   │
                   ▼
      permissions · checkpoints · compaction · sessions
```

Everything that talks to the outside world is behind an interface: `Provider` for models, `Tool` for actions, callbacks for the UI. That is what lets the same loop run against OpenRouter, a local Ollama server, a fake provider in tests, or a future Anthropic adapter.

## Request lifecycle

A single model call crosses four wire translations, each in its own function:

```
our Message / ToolSpec list
        │  build_request_body()            (openrouter.py, 1.2b)
        ▼
Chat Completions JSON body
        │  OpenRouterProvider.stream()     (openrouter.py, 1.2d)
        ▼
HTTP POST + SSE byte stream
        │  parse_sse()                     (sse.py, 1.2a)
        ▼
SSEEvent stream
        │  events_from_openai_stream()     (openrouter.py, 1.2c)
        ▼
StreamEvent stream  ──►  run_turn()        (loop.py, 1.3b)
```

And a full turn repeats the last step:

```
run_turn(history, user_input, opts)
  append user message ──► notify callbacks.on_message
  loop up to max_iterations:
    check abort signal
    stream provider(history, tool specs, system, model, max_tokens)
      forward every event to callbacks.on_event
      error event → stop ("error", or "aborted" if the signal was set)
      message_done → save assistant message, stop_reason, add usage
    append assistant message
    tool calls?
      no  → return the model's stop reason
      yes → run each call through execute_tool_call()
            append ONE user message containing all tool results, in order
  return "max_iterations"
```

## Core contracts

### Messages and content blocks (`haaarrr/types.py`)

The internal format mirrors Anthropic's content-block model rather than the OpenAI wire format, because typed blocks generalise better across providers. Everything is plain dicts, so sessions are trivially JSON-serialisable.

- `Message = {"role": "user" | "assistant", "content": list[ContentBlock]}`
- Blocks: `text`, `thinking` (with optional `signature` or OpenRouter `details`), `tool_use` (`id`, `name`, `input` dict), `tool_result` (`tool_use_id`, `content`, optional `is_error`)
- `Usage`: `input_tokens`, `output_tokens`, optional `cache_read_tokens`, `cache_write_tokens`, `cost_usd`
- `StopReason`: `end_turn`, `tool_use`, `max_tokens`, `refusal`, `aborted`, `max_iterations`, `error`

The adapter translates in both directions: our assistant message becomes `content` + `tool_calls` (with JSON-string arguments), and each `tool_result` becomes its own `role: "tool"` message placed before any user text.

### Provider protocol (`haaarrr/providers/provider.py`)

```python
class Provider(Protocol):
    name: str
    def stream(self, req: ProviderRequest) -> AsyncIterator[StreamEvent]: ...
```

`ProviderRequest` carries `model`, `system`, `messages`, `tools` (a list of `ToolSpec` dataclasses), `max_tokens`, optional `effort` and `signal`.

`StreamEvent` is a plain dict with a `type` key:

| Type | Payload |
|---|---|
| `text_delta` | `text` |
| `thinking_delta` | `text` |
| `tool_call_start` | `id`, `name` |
| `tool_call_delta` | `id`, `partial_json` |
| `message_done` | `message`, `stop_reason`, `usage` |
| `error` | `error` |

Rules the loop relies on:

- **Never raise out of `stream()`.** Network failures, HTTP 401/402/429, mid-stream provider errors all become `error` events.
- **Exactly one `message_done`** on success, carrying the fully assembled assistant message. The loop only needs that one; deltas exist for the UI.
- **Streamed tool calls arrive in fragments** keyed by `index`. The first fragment carries `id` and `name`; later ones carry pieces of the `arguments` JSON string. The adapter buffers per index and parses only at the end.
- **Bad tool JSON never raises.** It becomes `{"_parse_error": ..., "_raw": ...}`, which the loop turns into an error tool result so the model can correct itself next turn.
- **Errors after partial output still stop the turn.** No `message_done` follows an `error`, so the loop never runs truncated tool calls.

`complete(provider, req)` is a small helper that drains a stream and returns the single `message_done`, used by non-interactive callers such as compaction and workflows.

### Tool protocol (`haaarrr/tools/tool.py`)

A tool is a `name`, a model-facing `description`, a JSON-Schema `input_schema`, a `read_only` flag, and an async `execute(input, ctx) -> str`.

- `ToolContext` carries the project `cwd`, the set of absolute paths read this session (`read_files`), and an abort `signal`.
- `ToolRegistry` holds tools, exposes `names()`, `get(name)`, `specs()`.
- Expected failures raise `ToolError`; the loop converts any exception into an `is_error` result.
- `execute_tool_call` validates in a fixed order: unknown tool → `_parse_error` input → missing required schema field → permission gate → execute (catching exceptions). It **never raises**: every failure is a `tool_result` the model can read. Success results omit the `is_error` key entirely.

## The agent loop (`haaarrr/agent/loop.py`)

`AgentOptions` bundles provider, model, system prompt, registry, tool context, token/effort limits, `max_iterations`, the optional permission gate, the abort `signal`, and `LoopCallbacks`.

`LoopCallbacks` has four optional hooks:

- `on_event(StreamEvent)` — every streamed event, for live UI rendering
- `on_tool_start(call)` / `on_tool_end(call, result)` — status lines
- `on_message(message)` — called for every message appended to history; may be sync or async (the session store hooks in here)

Invariants enforced by `run_turn`:

1. **All results for one assistant message go in ONE user message, in call order.** Splitting them teaches models to stop making parallel calls and can violate the provider's expected structure.
2. **Stop reasons are respected.** `refusal` or `max_tokens` with tool calls present returns without running the tools, because arguments may be truncated.
3. **Usage accumulates across iterations** into one per-turn `Usage`, including cache reads and cost.
4. **`max_iterations` is a circuit breaker**; when it trips, every `tool_use` still has its matching `tool_result`.
5. **Abort leaves valid history.** If the signal fires with tool calls pending, placeholder `"Interrupted by user."` results are appended for every pending call before returning `aborted`. This avoids an assistant `tool_use` with no matching result poisoning the next request.
6. **Error vs aborted:** a provider `error` event returns `aborted` if the signal was set, otherwise `error`.

## Tools

The default set lives in `tools/index.py`: `read_file`, `list_files`, `grep`, `write_file`, `edit_file`, `bash`. The app-level stack adds `task`, `use_skill` and `extract` from later stages.

- **Path jail (`tools/paths.py`, 1.5a).** Every path resolves against the resolved project root; escapes (including prefix tricks like `/proj-evil`) raise `ToolError`. Only resolved paths matter — `..foo` is a legal filename.
- **`read_file` (1.5b).** Line-numbered output (`"{n:>6}\t{line}"`), `offset`/`limit`, a continuation footer, `(empty file)` for empty files, and it records the absolute path in `ctx.read_files`.
- **`list_files` (1.5c).** Globs from a base directory, filters ignored dirs (`node_modules`, `.git`, `.venv`, `__pycache__`, …), returns cwd-relative POSIX paths sorted, caps at 500 with a footer.
- **`write_file` (2.1a).** Creates parent directories, refuses to overwrite an existing file not present in `ctx.read_files`, writes UTF-8, records the path, reports bytes.
- **`edit_file` (2.1b).** Exact `old_string → new_string` replacement with a read-first guard, a uniqueness requirement unless `replace_all`, and explicit errors for identical strings, empty `old_string`, missing matches, or multiple matches. Replacement is literal `str.replace`, never regex.
- **`grep` (2.2).** Runs `rg` via an argument list (never a shell string) with `--line-number --no-heading --color never`, optional `-i` and `--glob`, and `--` before the pattern. Exit 1 is "No matches found."; exit 2 raises `ToolError` with stderr; a missing `rg` becomes an actionable `ToolError`.
- **`bash` (1.5d, 2.3b).** Runs `bash -c` in the project cwd with stdout then stderr, reports non-zero exit as `[exit code N]` (not a tool error), truncates output with `truncate_middle`, and supports timeouts and abort by killing the whole process group (`start_new_session=True` + `killpg`).
- **`truncate_middle` (2.3a).** Keeps the head and tail and cuts the middle with a `... [N characters truncated] ...` marker. Errors and summaries live at the ends of output; the bulky middle is expendable.

## Permissions and safety

### Rules (2.4)

A rule is `{"tool": name | "*", "pattern"?: glob, "decision": "allow" | "ask" | "deny"}`.

- `subject_of(call)` extracts what a pattern matches: the command for `bash`, the path for file tools, the pattern for `grep`, `""` otherwise.
- `match_pattern(pattern, subject)` is a tiny glob: split on `*`, `re.escape` the other pieces, join with `.*`, and `fullmatch` with `DOTALL`. Only `*` is special; everything else is literal, and the whole subject must match. So `git *` does not match `sudo git push`, and `ls` does not match `ls; rm -rf /`.
- `evaluate(rules, call)` collects matching rules and applies precedence: **deny > allow > ask**. With no matching rules, read-only tools (`read_file`, `list_files`, `grep`) default to allow and everything else to ask.
- `PermissionChecker.check` returns immediately for allow/deny; for ask it calls the prompt. Answers: `once` (run this time), `always` (append an exact allow rule for `subject_of(call)`, then run), `deny`. With no prompt function (headless mode) an ask is denied — the safe default.
- `ask_permission` in the REPL prints the formatted call, reads `y/a/n` through `asyncio.to_thread`, and treats EOF as deny.

### Levels, classifier and checkpoints (stage 5)

- `Mode` is `code` or `chat`: chat uses a conversation prompt and a read-only tool set; code keeps everything.
- `classify_command(cmd)` labels a shell command `safe`, `risky` or `unknown` using a read-only allowlist and flags for destructive patterns (`rm`, `sudo`, pipes into shells, redirects, force flags).
- Permission levels sit on top of the rules: `manual` (default), `auto-safe` (auto-allow edits inside the cwd to files already read, plus shell commands classified safe; everything else still asks), `yolo` (allow everything, but explicit deny rules still win).
- `CheckpointStore` snapshots a file before write/edit so `/undo` can restore the last change or remove a newly created file. `CheckpointedTool` wraps edit tools to take the snapshot; a failed write leaves no snapshot.
- Slash commands: `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`.

## Context and sessions (stage 4)

- **Sessions (`session/store.py`, 4.1).** One append-only JSONL file per session under the configured session directory. Line 1 is `{"type":"meta","id","createdAt","cwd","model"}`; messages are `{"type":"message","ts","message"}`; compaction entries store the replacement history. Loading skips corrupt lines and lets the latest compaction replace earlier messages. The CLI exposes `-c` (continue latest) and `-r <id>` (resume specific).
- **Compaction (`agent/compaction.py`, 4.2).** Truncate or summarize older turns before the context window fills; `should_compact` runs between turns, and stage 10 adds a mid-turn check in `run_turn`.
- **Project instructions (`agent/system_prompt.py`, 4.3).** Loads `AGENTS.md` / `CLAUDE.md` walking up the directory tree from cwd (outermost first, stopping at an optional boundary), wrapped in `<project_instructions>` in the system prompt.

## Interpretability (stage 6)

- `explain.py`: `describe_tool_call(call)` in plain English, `explain_command(cmd)` splitting pipelines/`&&` and looking up each program in a glossary with risk labels, and `summarize_result(call, result)` for one-line outcomes.
- `trace.py`: `TraceEvent` dataclass (`kind`: route, workflow, spawn, tool, result, compaction; `reason`) and a `Tracer` sink. Loop, router, selector and spawner all emit into it — it is the single source for displays.
- `ui/flow.py` (Rich): `render_workflow(name, steps, active)` draws the flowchart and `render_agent_tree(tree)` draws live parent/child agents with tier, status and cost. `--explain` toggles verbose narration.

## Routing (stage 7)

- Config has two tiers: `local` (Ollama's OpenAI-compatible endpoint via `HAAARRR_LOCAL_*`) and `remote` (OpenRouter). `check_local_health` runs at startup; if the local server is down, everything routes remote and the trace says so.
- `classify_task(text, signals)` chooses a difficulty from heuristics (length, keywords, whether edits or multiple files are involved) and optionally a local-model classifier.
- `route(task, step_kind)` returns `RouteDecision(tier, model, reason)`.
- `RoutedProvider` implements the `Provider` protocol: cheap step kinds (titles, summaries, compaction, classification, simple chat) go local; edits and debugging go remote. It escalates local → remote on broken tool JSON, repeated tool errors or max iterations, and records usage and cost per tier.

## Workflows (stage 8)

Six patterns sit on top of `complete()`/`run_turn`, each with a static step graph for `ui/flow.py`:

| Workflow | Pattern |
|---|---|
| `direct` | the plain agent loop |
| `prompt_chain` | draft → refine → final |
| `routing` | classify the task, answer with a specialised prompt |
| `parallelization` | split into independent subtasks (or vote across samples) |
| `orchestrator_workers` | a planner invents subtasks, workers run them, results are synthesised |
| `evaluator_optimizer` | generate → critique → revise |

`workflows/selector.py` asks a cheap model (local when available) for JSON `{workflow, reason, params}`, validates it against the registry, falls back to heuristics and finally to `direct`. `/workflow` overrides the choice.

## Subagents (stage 9)

- `decide_spawn(task, state)` returns `SpawnDecision(spawn, reason, role, tools, tier)`. Spawn only when work is independent/parallelizable, context-heavy, or needs a narrow tool set. Hard limits: depth ≤ 2, concurrency ≤ 3, per-child token budget.
- `TaskTool` runs a child `run_turn` with a fresh history and a scoped registry (`scoped_registry`). Read-only roles may run in parallel; writers are serialized. The parent gets only the child's final text plus usage; child permissions never exceed the parent's.
- `AgentTree` tracks parent/child agents and feeds `render_agent_tree`. Every spawn decision and reason is traced before it happens.

## Efficiency (stage 10)

- `bench.py`: `CountingProvider` wraps any provider and records requests, input/output tokens and characters sent; `format_table` renders before/after tables.
- `scripts/benchmark.py`: fixed-fixture scenarios covering parallel reads, context re-sending, and local/remote routing. Current reference numbers are in [BENCHMARKS.md](BENCHMARKS.md).
- `agent/parallel.py`: consecutive read-only tool calls in one assistant message run with `asyncio.gather`, keeping results in call order.
- `providers/retry.py`: `is_retryable`, full-jitter `backoff_delay`, and `RetryingProvider`, which retries only errors that arrive before any output has been yielded.
- `agent/context.py`: `trim_stale_results`, `dedupe_reads`, and `should_compact_mid_turn`.
- `budget.py`: per-session token/cost budget (`--max-cost`), surfaced in the status line.

## Skills and extraction (stage 11)

- `skills.py`: loads `SKILL.md` files with frontmatter (`name`, `description`, `mode`, `tools`) from built-ins, `~/.haaarrr/skills`, then `.haaarrr/skills`. Only skill names and descriptions enter the system prompt; `UseSkillTool` (or `/skill <name>`) loads the body on demand. The 11 built-in skills live in `haaarrr/skills_builtin/`: `explain-code`, `explain-command`, `fix-bug`, `write-tests`, `code-review`, `refactor-safely`, `commit-message`, `summarize-document`, `extract-structured`, `research-and-answer`, `tutor`.
- `tools/extract.py`: asks a model for JSON matching a schema, validates the result and retries once with the validation error if needed.

## Module map

| Path | Role | Stage ids |
|---|---|---|
| `haaarrr/__main__.py` | entry point; runs `cli.main` under `asyncio.run` | given |
| `haaarrr/cli.py` | flag parsing, wiring, headless/REPL dispatch | 1.1 |
| `haaarrr/types.py` | messages, blocks, usage, stop reasons, helpers | given |
| `haaarrr/config.py` | env + `.env` → config | given |
| `haaarrr/providers/sse.py` | SSE stream parser | 1.2a |
| `haaarrr/providers/openrouter.py` | request building, stream events, HTTP provider | 1.2b–d, 3.1, 3.2 |
| `haaarrr/providers/anthropic.py` | optional native Anthropic Messages adapter | 3.3 |
| `haaarrr/providers/retry.py` | retrying provider and backoff | 10.3 |
| `haaarrr/agent/loop.py` | tool execution, the agent loop, interrupts | 1.3, 2.5 |
| `haaarrr/agent/system_prompt.py` | prompt assembly, project instructions | 1.4, 4.3 |
| `haaarrr/agent/compaction.py` | context compaction | 4.2 |
| `haaarrr/agent/parallel.py` | parallel read-only tool execution | 10.2 |
| `haaarrr/agent/context.py` | stale trimming, read dedupe, mid-turn compaction | 10.4 |
| `haaarrr/tools/` | tool registry and the six default tools, `extract` | 1.5, 2.1–2.3, 11.3 |
| `haaarrr/permissions.py` | rules, matching, checker, permission levels | 2.4, 5.3 |
| `haaarrr/safety.py` | shell-command classification | 5.2 |
| `haaarrr/checkpoints.py` | snapshots and undo wrapper | 5.4 |
| `haaarrr/modes.py` | code/chat prompts and tool filtering | 5.1 |
| `haaarrr/session/store.py` | JSONL session persistence | 4.1 |
| `haaarrr/explain.py` | plain-English descriptions and result summaries | 6.1, 6.2 |
| `haaarrr/trace.py` | trace events and tracer sink | 6.3 |
| `haaarrr/routing.py` | router, health check, routed provider | 7.1–7.3 |
| `haaarrr/budget.py` | token/cost budget | 10.5 |
| `haaarrr/bench.py` | counting provider and table formatting | 10.1 |
| `haaarrr/skills.py` | skill loading, prompt section, `use_skill` | 11.1 |
| `haaarrr/workflows/` | six workflow patterns, selector, base types | 8.x |
| `haaarrr/agents/` | spawn policy, subagent runner, task tool, tree | 9.x |
| `haaarrr/ui/repl.py` | interactive loop, streaming display, permission prompt | 1.6, 2.4e |
| `haaarrr/ui/commands.py` | slash commands and session state | 5.1d, 5.3c, 5.4d, 8.3, 11.1e |
| `haaarrr/ui/flow.py` | Rich workflow diagram and agent tree | 6.4 |
| `haaarrr/app.py` | assembles stages 5–11 into one stack | given |
| `haaarrr/sandbox.py` | optional bwrap/Docker/Podman wrapper for bash | extension |
| `haaarrr/git_checkpoints.py` | durable git checkpoint commits and worktrees | extension |
| `haaarrr/hooks.py` | lifecycle hook scripts around tools/permissions/sessions/compaction | extension |
| `haaarrr/mcp.py` | stdio MCP JSON-RPC client and tool adapter | extension |
| `haaarrr/evals.py` | isolated task runner, results summary, trajectory output | extension |
| `haaarrr/repo_map.py` | lightweight symbol index + repo_map/search_symbols tools | extension |
| `haaarrr/attachments.py` | image and document extraction/attachment blocks | extension |
| `haaarrr/jsonc.py` | JSON-with-comments stripping for config files | extension |
| `scripts/benchmark.py` | benchmark scenarios | given |
| `tests/` | one file per area, named by TODO id, plus fixtures | given |
| `ts/` | TypeScript/Bun mirror of stages 1–4 | template |

## Project layout

```
haaarrr/
  cli.py, __main__.py        entry point, argument parsing, wiring
  types.py, config.py        messages, usage, env → config
  providers/                 SSE, OpenRouter, Anthropic, retry
  agent/                     loop, system prompt, compaction, parallel
  tools/                     file, shell, grep, extract, registry
  permissions.py, safety.py  rules, levels, command classification
  checkpoints.py             snapshots and /undo
  session/store.py           JSONL sessions
  routing.py                 local/remote tiers and escalation
  workflows/                 six patterns, base protocol, selector
  agents/                    spawn policy, scoped subagents, tree
  explain.py, trace.py       narration and the event bus
  ui/                        REPL, slash commands, Rich flow/tree
  skills.py                  SKILL.md loader
  skills_builtin/            11 built-in skills
  app.py                     wires stages 5–11 together
scripts/benchmark.py         efficiency measurement
docs/                        roadmap, progress, architecture, design, benchmarks
tests/                       unit + integration tests, fixtures
ts/                          TypeScript/Bun template (stages 1–4)
```

## Testing and verification

- Every step has tests named after its id (`test_1_2a_...`). Select with `.venv/bin/pytest -k "1_2a"`; beware that `-k "1_1a"` also matches `test_11_1a`.
- Providers are faked in tests with `FakeProvider`/`EchoProvider` and `httpx.MockTransport`; SSE streams come from recorded fixtures in `tests/fixtures/`. No network or API key is required.
- `tests/helpers.py` provides `temp_dir`, fixture loaders, chunked byte streams and mock HTTP clients.
- `mypy --strict` covers both `haaarrr` and `tests` and must stay clean.
- `tests/test_app.py` checks that `build_stack` wires the stage 5–11 components together once those stages work; the ten or so `test_5_...`/`test_8_...` tests in other files similarly guard later-stage behaviour.
