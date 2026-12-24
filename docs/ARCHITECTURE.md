# Architecture

This document describes the internal structure of haaarrr. For the reasons behind it, refer to [DESIGN.md](DESIGN.md).

## Overview

```
user input
   │
   ▼
CLI / TUI ──► agent loop ──► provider adapter ──► LLM API
                   │                ▲
                   │                └── text, reasoning and tool-call parts
                   ▼
                tools ──► files, search, shell, MCP
                   │
                   ▼
      permissions · checkpoints · compaction · sessions
```

Models are behind the `Provider` interface. Actions are behind the `Tool` interface. The interface code receives events through callbacks. Thus, tests can use a fake provider.

## One model call

```
Message and ToolSpec lists
        │  build_request_body()            (providers/openrouter.py)
        ▼
Chat Completions JSON
        │  OpenRouterProvider.stream()
        ▼
HTTP POST and SSE bytes
        │  parse_sse()                     (providers/sse.py)
        ▼
SSE events
        │  events_from_openai_stream()
        ▼
StreamEvent values ──► run_turn()          (agent/loop.py)
```

## One turn

```
run_turn(history, user_input, opts)
  add the user message
  repeat up to max_iterations:
    stop if the abort signal is set
    stream the model reply and send each event to the callbacks
    stop on an error event
    add the assistant message
    if there are no tool calls: return
    run each tool call
    add ONE user message with all tool results, in order
  return "max_iterations"
```

## Contracts

### Messages (`haaarrr/types.py`)

The internal format uses content blocks, as the Anthropic API does. All values are plain dictionaries, so they convert to JSON easily.

- `Message = {"role": "user" | "assistant", "content": list[ContentBlock]}`
- Block types: `text`, `thinking`, `tool_use`, `tool_result` and image blocks.
- `Usage` holds input, output and cache tokens, and the cost.
- `StopReason` is `end_turn`, `tool_use`, `max_tokens`, `refusal`, `aborted`, `max_iterations` or `error`.

The OpenRouter adapter converts each `tool_result` into a `role: "tool"` message.

### Provider (`haaarrr/providers/provider.py`)

```python
class Provider(Protocol):
    name: str
    def stream(self, req: ProviderRequest) -> AsyncIterator[StreamEvent]: ...
```

| Event type | Data |
|---|---|
| `text_delta` | `text` |
| `thinking_delta` | `text` |
| `tool_call_start` | `id`, `name` |
| `tool_call_delta` | `id`, `partial_json` |
| `message_done` | `message`, `stop_reason`, `usage` |
| `error` | `error` |

A provider obeys these rules:

- `stream()` does not raise an exception. It reports network and API failures as `error` events.
- A successful stream has exactly one `message_done` event.
- No `message_done` event follows an `error` event. Thus, the loop does not run incomplete tool calls.
- The adapter collects the parts of each tool call by index. It parses the JSON at the end.
- Incorrect tool JSON becomes `{"_parse_error": ..., "_raw": ...}`. The loop returns an error result to the model.

`complete(provider, req)` reads a full stream and returns the `message_done` event.

### Tool (`haaarrr/tools/tool.py`)

A tool has a `name`, a `description`, an `input_schema`, a `read_only` flag and an async `execute(input, ctx)` method.

- `ToolContext` holds the project directory, the files that were read, the abort signal and the sandbox settings.
- A tool raises `ToolError` for an expected failure.
- `execute_tool_call` does these checks in order: tool name, JSON, necessary fields, permission. Then it runs the tool.
- `execute_tool_call` always returns a result. A failure is a result with `is_error`.

## Agent loop (`haaarrr/agent/loop.py`)

`LoopCallbacks` has four optional functions: `on_event`, `on_tool_start`, `on_tool_end` and `on_message`. The session store uses `on_message`.

The loop keeps these rules:

1. All tool results for one assistant message are in one user message, in call order.
2. On `refusal` or `max_tokens`, the loop does not run tools.
3. It adds the usage of all iterations.
4. On abort, each pending tool call gets an "Interrupted by user." result. The history stays valid.
5. Consecutive read-only calls run at the same time.

## Tools

The default tools are `read_file`, `list_files`, `grep`, `repo_map`, `search_symbols`, `write_file`, `edit_file` and `bash`. The application also adds `use_skill`, `extract`, `task` (code mode only) and MCP tools.

- **Path check:** file tools accept only paths inside the project directory.
- **`read_file`:** returns numbered lines and records the path.
- **`write_file`:** does not replace an existing file that the agent did not read.
- **`edit_file`:** replaces exact text. The text must occur one time, unless `replace_all` is set.
- **`grep`:** runs `rg` with an argument list, not through a shell.
- **`bash`:** runs in the project directory. On abort or timeout, it stops the full process group.
- **Long output:** `truncate_middle` keeps the start and the end.

## Permissions and safety

A rule is `{"tool": name | "*", "pattern"?: glob, "decision": "allow" | "ask" | "deny"}`. Only `*` is special in a pattern. The pattern must match the full text.

Policies are checked first. Then `deny` has priority over `allow`, and `allow` has priority over `ask`. With no rule, `read_file`, `list_files`, `grep`, `repo_map` and `search_symbols` are allowed and other tools ask.

- `safety.py` classifies a shell command as `safe`, `risky` or `unknown`. This is not a security boundary.
- `permissions.py` applies the levels `manual`, `auto-safe` and `yolo`.
- `checkpoints.py` saves a file before a change, for `/undo`.
- `git_checkpoints.py` saves the full tree in a git commit that is not on a branch.
- `sandbox.py` can put `bash` in `bwrap`, Docker or Podman.

## Sessions and context

- **Sessions:** each session is one JSONL file. haaarrr only adds lines to it.
- **Compaction:** a model writes a summary of old turns. Recent turns stay. Compaction runs between turns and after a context overflow error.
- **Smaller requests:** `run_turn` shortens old results and removes repeated reads from the request. The saved history does not change.
- **Project instructions:** haaarrr loads `AGENTS.md` and `CLAUDE.md` from the current directory and its parents.

## Other subsystems

- **Explanations:** `explain.py` describes tool calls. `trace.py` records events. `ui/flow.py` draws workflows and agent trees.
- **TUI:** the Textual interface is in `ui/tui/`. `banner.py` draws the wordmark for an empty conversation. `git_status.py` gives the sidebar Git panel and the per-line marks in the file viewer.
- **Routing:** `routing.py` sends simple steps to a local model. It sends a failed step to the remote model.
- **Workflows:** `direct`, `prompt_chain`, `routing`, `parallelization`, `orchestrator_workers` and `evaluator_optimizer`. A selector asks a model to choose one. It can also use simple rules.
- **Subagents:** the `task` tool runs a child agent with a new history and limited tools. The maximum depth is 2 and the maximum number at one time is 3. A child cannot have more permissions than its parent.
- **Skills:** only names and descriptions are in the system prompt. The model loads the full text when necessary.
- **Hooks:** commands that run at set events. A failed hook blocks the action.
- **MCP:** a JSON-RPC client over stdio.
- **Repository map:** Python syntax trees for Python, and simple patterns for other languages.
- **Attachments:** images become base64 blocks. haaarrr gets text from documents on your computer.

## Module map

| Path | Function |
|---|---|
| `haaarrr/__main__.py` | Start point |
| `haaarrr/cli.py` | Flags and assembly |
| `haaarrr/app.py` | Assembly of modes, workflows, subagents and skills |
| `haaarrr/types.py`, `config.py`, `jsonc.py` | Data types and settings |
| `haaarrr/providers/` | SSE parser, OpenRouter, Anthropic and retry |
| `haaarrr/agent/` | Loop, system prompt, compaction, parallel calls, context |
| `haaarrr/agents/` | Subagents and agent tree |
| `haaarrr/tools/` | Tools and registry |
| `haaarrr/workflows/` | Workflows and selector |
| `haaarrr/session/` | Session storage |
| `haaarrr/permissions.py`, `safety.py`, `sandbox.py` | Safety |
| `haaarrr/checkpoints.py`, `git_checkpoints.py` | Undo and checkpoints |
| `haaarrr/hooks.py`, `mcp.py` | Extensions |
| `haaarrr/skills.py`, `skills_builtin/` | Skill loader and 11 skills |
| `haaarrr/routing.py`, `budget.py`, `bench.py` | Cost and efficiency |
| `haaarrr/repo_map.py`, `attachments.py` | Code map and attachments |
| `haaarrr/explain.py`, `trace.py`, `evals.py`, `modes.py` | Explanations, events, evaluation and modes |
| `haaarrr/ui/` | Plain interface, commands, diagrams and `tui/` |
| `haaarrr/ui/tui/` | Textual interface: panels, wordmark, git status, viewer and agent diagram |
| `scripts/benchmark.py` | Benchmark |
| `tests/` | Tests and recorded streams |
| `ts/` | TypeScript exercise |
