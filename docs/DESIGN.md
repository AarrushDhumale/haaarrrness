# Design decisions

This document explains *why* haaarrr is built the way it is. Each section states the choice, the reasoning, the trade-off, and what to compare it against once you have it working. For the mechanics of each module, see [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Raw HTTP and hand-parsed SSE, no SDK

**Choice.** The provider uses `httpx` directly and parses Server-Sent Events by hand for OpenRouter's Chat Completions endpoint (with an optional native Anthropic adapter in stage 3.3).

**Why.** The wire format is the thing worth learning:

- streaming responses arrive as SSE events with a blank-line delimiter, comment keep-alives and multi-line `data:` fields
- tool calls stream as fragments keyed by an index — the name arrives once, the arguments arrive as pieces of a JSON string
- errors can appear as an HTTP status *or* as an error object in the middle of a 200 stream

An SDK hides all of that behind an iterator. Doing it by hand makes the retry layer (10.3), the second adapter (3.3) and prompt caching (3.1) make sense rather than feel like boilerplate.

**Trade-off.** More code than `pip install openai`, and provider quirks become your problem. In production you would use an SDK; the README says so explicitly.

**Compare next.** Once stage 1 works, skim how `pi-mono/packages/ai` and `opencode` assemble streamed tool calls and see which edge cases they handle that yours doesn't.

## 2. Exact-match edits, not patches or line ranges

**Choice.** `edit_file` replaces one exact `old_string` with `new_string`. It must match uniquely unless `replace_all` is set, and the file must have been read first.

**Why.**

- Line numbers go stale the moment anything above them changes, and models are unreliable at emitting valid unified diffs.
- Exact match fails loudly and gives the model an actionable error: "found 2 times; add more context or set `replace_all`". It learns from the message.
- Requiring uniqueness forces enough surrounding context that the model cannot silently edit the wrong occurrence.
- Replacement is literal `str.replace`, so `\1`, `$&` and backslashes in `new_string` have no special meaning.

`write_file` has its own guard: it refuses to overwrite an existing file that is not in `ctx.read_files`, so the model has to look before it clobbers.

**Trade-off.** More round trips than an `apply_patch`-style format, and a model that doesn't reproduce whitespace exactly will hit "not found" errors (mitigated by the hint in the error).

**Compare next.** Aider's edit-format write-up compares whole-file, unified diff, search/replace and "architect" modes. opencode's edit tool tries several fuzzy-matching strategies; pi keeps the simple exact version.

## 3. Autonomy is only safe when it is reversible

**Choice.** Two layers decide what the agent may do without asking:

1. **Rules and permission levels** decide *whether* a call runs.
   - Rules are `{tool, pattern?, decision}` with deny > allow > ask precedence. A deny rule can never be overridden by an allow.
   - Defaults are conservative: read-only tools allowed, everything else asks.
   - Permission levels are `manual` (ask for everything non-read-only), `auto-safe` (auto-allow edits to files already read and commands classified safe) and `yolo`. Deny rules and hard-deny policies always win, even under `yolo`.
   - Project rules/policies live in JSON/JSONC config; “always” approvals persist to a project approvals file but can never override a hard-deny policy.
   - `PermissionRequest` hooks can also allow/deny before prompting; headless mode has no prompt function, so "ask" becomes "deny".
2. **Checkpoints** decide whether you can take it back. Files are snapshotted before `write_file`/`edit_file`, and `/undo` restores the last change or removes a newly created file. A failed write leaves no snapshot. Optional git-backed checkpoints store dangling whole-tree commits without moving HEAD, and `--worktree` runs in a separate checkout.
3. **Shell risk** is classified separately (read-only allowlist vs risky operations/redirections/expansion) for `auto-safe`; an optional OS sandbox (`bwrap`, Docker, Podman) can confine `bash` itself when stronger isolation is wanted.

**Why.** Handing an LLM a shell is only reasonable if mistakes are bounded and reversible. Auto-approval is justified by *reversibility*, not by trusting the model: a bad edit to a file you can restore is a different risk from an unreviewed `rm -rf`.

**Trade-off.** Strict matching means legitimate commands may still prompt. That is the intended default; loosening it is an explicit choice (`/permissions auto-safe` or `--yolo`), and the deny list stays authoritative.

**Compare next.** Claude Code's and opencode's permission docs, and the shell wording of "auto-safe" — what counts as read-only is a judgment call.

## 4. Errors are data, never exceptions

**Choice.** Two of the most important functions never raise to their caller:

- `Provider.stream()` turns HTTP failures, network errors, mid-stream error events and aborts into `{"type": "error", "error": ...}` events. It emits no `message_done` after an error, so the loop never treats a half-finished message as complete.
- `execute_tool_call()` always returns a `ToolResultBlock`. Unknown tools, bad JSON from the model, missing required fields, permission denials and tool exceptions all become `is_error: true` results with a readable message.

**Why.** Models self-correct when they can read their own mistakes. "Invalid JSON in tool input: ..." lets the model fix its call next iteration; an uncaught exception would end the turn instead. The provider contract similarly keeps the loop simple: it never needs `try/except` around model calls.

**Trade-off.** Bugs in tool code get reported to the model as text rather than crashing loudly. During development, read the `is_error` results closely — a real bug looks like a model problem.

## 5. Truncate, then summarize

**Choice.** Context growth is managed in layers:

- Tool outputs are capped immediately: `truncate_middle` keeps the head and tail of long bash/grep output with a `... [N characters truncated] ...` marker.
- Old tool results are shortened before they are re-sent, and repeated `read_file` of an unchanged file is deduped to a reference; `run_turn` sends trimmed/deduped copies while keeping persisted history intact.
- Compaction runs between turns when estimated tokens exceed `context_window - reserve_tokens`: older user turns are summarized into a structured Markdown summary (goal/progress/decisions/next steps/critical context, plus read/modified files), recent turns are kept nearly verbatim, and the replacement history is persisted. Repeated compactions carry the previous summary forward; an overflow error triggers a compact-and-retry in the REPL.
- A mid-turn threshold helper exists and old results/reads are trimmed, but automatic model-summarization compaction is not invoked inside a single `run_turn` yet.
- Sessions are append-only JSONL so compaction is recorded as a new entry rather than rewriting history.

**Why.** Context is the scarce resource: every iteration re-sends the whole conversation. Cutting the middle of a long command's output keeps the command at the start and the error at the end, which are the parts that matter. Summarizing old turns preserves intent while dropping bulk. And because compaction is recorded, resuming a session loads the compacted view.

**Trade-off.** Summaries lose detail and can lose a fact that turns out to matter later. Truncation is cheap and deterministic, so it is preferred when it is enough.

**Compare next.** Anthropic's "Effective context engineering" write-up, and later compare with OpenRouter's server-side context management.

## 6. A typed provider boundary and one batch per tool turn

**Choice.** Internally, messages are Anthropic-style content blocks (`text`, `thinking`, `tool_use`, `tool_result`) in plain dicts; provider adapters translate to and from each wire format. All results for one assistant message go back in a single user message, in call order.

**Why.**

- One internal format keeps the loop, tools, sessions and UI provider-agnostic. Swapping `base_url` to Ollama reuses the same adapter; adding Anthropic's native format is one more adapter rather than a second harness.
- Keeping the conversation as JSON-serialisable dicts makes session persistence trivial and keeps tests readable.
- The single-user-message rule matches what the model asked for: it issued several tool calls in one turn, and splitting the answers across messages teaches it to stop issuing parallel calls (and can violate the provider's expected structure).

**Trade-off.** Every new provider feature (cache controls, reasoning details) needs translation work in both directions, and the two formats do not line up cleanly — tool results become separate messages, arguments are JSON strings, reasoning has to be sent back unchanged.

## 7. Local first, escalate on failure

**Choice.** Stage 7 splits work across two tiers: a local Ollama model (OpenAI-compatible, same adapter with a different `base_url`) for cheap steps — titles, summaries, compaction, classification, simple chat — and the remote API model for edits and debugging. `RoutedProvider` escalates local → remote when the local model errors or emits broken tool JSON. Usage and cost are recorded per tier; the CLI checks local health when `HAAARRR_LOCAL_MODEL` is set and routes REPL compaction through the router.

**Why.** Most steps in an agent session are not hard, and paying frontier-model prices for them is waste. Escalation makes a weaker local model safe to use: the failure mode is "this step falls back to remote", not "the task fails". Recording usage per tier makes the savings measurable instead of assumed.

**Trade-off.** Two models mean two sets of quirks and a routing decision that can be wrong (a "cheap" step that fails and retries remote costs more than going remote directly). That is why the benchmark measures remote steps rather than assuming a win.

**Compare next.** Ollama's OpenAI compatibility docs, and the benchmark numbers in [BENCHMARKS.md](BENCHMARKS.md).

## 8. Optional sandbox over a path jail

**Choice.** The file tools always resolve paths inside the project root (`resolve_in_cwd`), but `bash` is a real shell, so a path jail cannot contain it. When requested, `sandbox.py` wraps `bash` in bubblewrap/Docker/Podman with only the project writable and network disabled by default; explicit wrappers fail closed if unavailable.

**Why.** Permissions and checkpoints reduce accidental mistakes; OS isolation reduces the blast radius of a malicious or badly prompted command. Making it optional keeps the default workflow dependency-free.

**Trade-off.** Sandboxes add platform dependencies and can break commands needing system tools, home caches or network; container images and mounts need configuration. This is separate from approval flow, not a replacement for asking before risky calls.

## 9. Git-backed checkpoints and worktrees

**Choice.** Keep fast in-memory snapshots for write/edit undo, and optionally create dangling whole-tree git commits using a temporary index (without moving HEAD or stashing). For isolated attempts, `--worktree` creates a separate git worktree/branch.

**Why.** In-memory snapshots disappear on crash and cannot see shell edits. Git commit objects are durable and inspectable with normal git tools; worktrees make experiments safe to discard without touching the main checkout.

**Trade-off.** Git checkpoints capture the whole worktree, including untracked non-ignored files, and restoration removes files added after the checkpoint; ignored files and external side effects are outside the snapshot. Repos need at least one commit for worktree mode.

## 10. Extensibility through MCP and lifecycle hooks

**Choice.** Add a minimal stdio MCP client (`tools/list`, `tools/call`) and a configurable hook runner for tool, permission, session, prompt, and compaction events. Hook scripts receive JSON on stdin, use exit codes/JSON for decisions, and can rewrite tool input; hook events are integrated in the loop/permission/REPL paths rather than bolted onto a UI.

**Why.** MCP gives access to external tools without changing the core loop; hooks let users add deterministic policy/logging/automation. Both are small surfaces compared with a full plugin runtime and fit the teaching-oriented codebase.

**Trade-off.** MCP stdio only (no HTTP/SSE/OAuth/resources yet); hooks execute arbitrary local scripts and are trusted code, so failures fail closed and timeouts are enforced. A full plugin API remains future work.

## 11. Multimodal attachments as provider blocks

**Choice.** Images become internal `ImageBlock`s with base64 data and media type; documents are extracted locally to structured text blocks with a `<document>` wrapper. OpenRouter maps images to `image_url` data URLs and Anthropic maps them to native base64 image source blocks. CLI `--attach` and REPL `/attach` build the same internal message.

**Why.** Keeping one provider-agnostic internal message model means tools, sessions, compaction, and UIs do not need provider-specific attachment logic. Local extraction keeps document handling dependency-free and lets text-only models use PDFs/Office files too.

**Trade-off.** Base64 images inflate session JSONL size and consume context/image tokens (estimated at a fixed allowance in compaction); very large files are capped; PDF/Office extraction is best-effort (no OCR/layout for scanned PDFs). Attachment paths stay inside the project jail.

## 12. Evaluation and trajectories

**Choice.** Provide a small eval runner with isolated workspaces, built-in verifier tasks, JSON summary results, and JSONL trajectories; also let normal CLI runs write `--trajectory` logs and richer `-p --json` output.

**Why.** Without measurements, prompt/tool/context changes are guesses. Trajectory logs make runs inspectable and reusable for debugging or later benchmark harnesses.

**Trade-off.** Built-in tasks are tiny smoke checks, not Terminal-Bench/SWE-bench numbers. Running real benchmark subsets in Docker with reproducible scoring remains future work.

## 13. Dependency-free repo map and symbol search

**Choice.** Build a lightweight symbol index using Python `ast` for `.py` files and conservative line regexes for common languages, exposed as `repo_map` and `search_symbols` tools. No tree-sitter/LSP dependency.

**Why.** Grep alone gives little structural overview on unfamiliar codebases. A tiny symbol index improves navigation at low complexity and works offline; it can be used before/without a full LSP integration.

**Trade-off.** Regex parsers miss some declarations/dynamic code and lack type/reference resolution. A tree-sitter-based map and an LSP client are natural future upgrades.

## 14. Interactive UI progression and Textual TUI

**Choice.** Keep the plain ANSI REPL as a stable fallback and implement the full-screen Textual TUI (`haaarrr/ui/tui/`) for interactive terminals. The main chat column stays focused on user/assistant conversation. The sidebar contains **Files** (collapsible project tree with read/write/edit trace annotations and the tabbed file viewer) and the **Workflow** log (tool cards/diffs/results, workflow steps, notices, thinking). Compact clickable bottom widgets expose **Usage** (cost + context) and **Activity** (active tools + active agents/subagents); their modals show full details, with Activity rendering a boxed, connected agent/subagent diagram whose cards expose each task on hover/click. The CLI launches the TUI by default on a TTY; `--plain` forces the REPL and headless/non-TTY runs stay non-TUI.

**Why.** The engine is callback/trace-driven; the TUI reuses `LoopCallbacks`, a shared `TuiController` for turn/slash/compaction/session/budget logic, `PermissionBridge` + a modal for permission prompts, and existing sessions/workflows/attachments/budget state. Textual matches the Rich ecosystem and supports async workers/modals plus fast `Pilot` tests with fake providers.

**Trade-off.** Adds `textual>=8.0` and async worker/modal complexity. Keeping `--plain` fallback avoids breaking scripts/pipes and preserves the original REPL. Follow-up refinement ideas (workflow flow-chart panel, visual skill picker) remain in [TUI_PLAN.md](TUI_PLAN.md); collapsible files and tabbed foldable file viewer with Quick Open, dedicated workflow log, bottom usage/activity widgets, and interactive agent diagram, slash hints/completion, transcript pruning/search, responsive layout, and dark/light themes are implemented.
