# Progress log

Last updated: 2026-12-20.

This file exists so a new session — human or agent — can resume without re-reading the conversation. It records what is implemented, what is not, the decisions made along the way, and the next concrete steps. [docs/ROADMAP.md](ROADMAP.md) remains the master order; this file records progress against it.

## Where things stand

- **Repo:** `github.com/AarrushDhumale/haaarrrness`, branch `main`.
- **Latest state:** Stages 1–11 are implemented and all **298 tests pass**. Stage 10 adds counting/benchmark tables, parallel read-only tool execution, retrying providers, stale-result trimming/read dedupe/mid-turn compaction helpers, and the cost/token budget; Stage 11 adds `SKILL.md` loading, mode-filtered skill prompts, `use_skill`/`/skill`, schema-validated extraction with retry, and wires skills/extract/budget/retries into the CLI and REPL. The high-priority extension set added on 2026-12-20 is also included:
  - token-budget/structured compaction with file tracking, previous-summary carryover and REPL overflow recovery
  - persistent permission rules/hard-deny policies/saved approvals and an improved shell classifier
  - optional shell sandbox wrapper (`bwrap`, Docker, Podman) via `--sandbox`
  - git-backed whole-tree checkpoints (`--git-checkpoints`) and worktree mode (`--worktree`)
  - stdio MCP client/tools (`--mcp-config`), hooks (`--hooks`) with PreToolUse/PostToolUse/PermissionRequest/compact/session integration
  - eval harness (`python -m haaarrr.evals`), `--trajectory` logs, and richer `-p --json` output
  - lightweight repo map + `search_symbols` tool (no new dependencies)
  - multimodal input: image blocks through OpenRouter/Anthropic adapters and document extraction for pdf/docx/xlsx/pptx/odf/html/text/rtf via `--attach` or `/attach`
- **Tests:** **298 of 298 tests pass** (including the app integration tests and all 43 added extension tests). `mypy haaarrr tests` is clean. `scripts/benchmark.py` reproduces the reference parallel-read, context-reduction and local-routing numbers.
- **Template vs implementation:** the scaffold (all 102 stubs, 255 tests, wiring, docs) is complete, and **Stages 1–5 are implemented**.

## Earlier milestones (kept for context)
- **Answer key:** a complete private implementation lives outside this repo at `../haaarrr-answer-key` (255/255, `mypy` clean). It is a reference for unblocking, not for bulk copying, and it must never be pushed to this repo.
- **Note:** the "Latest commit" and old setup commands below describe the 2026-12-13 Stages 1–2 checkpoint. Current code additionally includes Stages 3–5 and the extension set above. Use `.venv/bin/pytest tests/test_*advanced.py tests/test_sandbox.py tests/test_git_checkpoints.py tests/test_hooks.py tests/test_mcp.py tests/test_evals.py tests/test_repo_map.py tests/test_multimodal.py` to run the new high-priority feature tests.

### Setup and commands

```bash
cd /home/aarrush/personal/projects/haaarrr
.venv/bin/pytest -q                    # 113 passed, 142 failed (current state)
.venv/bin/pytest -k "1_3" -q           # one section at a time
.venv/bin/mypy haaarrr tests           # strict; currently clean
.venv/bin/python -m haaarrr --help     # works
.venv/bin/python -m haaarrr -p "hi"    # stops at "set OPENROUTER_API_KEY" (no .env yet)
```

- Venv is Python 3.14.4; `pyproject.toml` pins mypy to 3.11 syntax — both fine today.
- No `.env` exists yet, so no live model calls. Stages 1–2 tests use fixtures and fakes and need no key.
- `rg` (ripgrep) is installed, which the stage 2.2 `grep` tool needs.

## Completed

| Id | File | What was built | Tests |
|---|---|---|---|
| 1.1a | `haaarrr/cli.py` | `parse_args`: short/long flags, value flags, `ValueError` messages for missing values and unknown options | 3 |
| 1.2a | `haaarrr/providers/sse.py` | `parse_sse`: chunk-safe, UTF-8-safe SSE parser; comments, CRLF, multi-line `data:`, final event without blank line | 12 |
| 1.2b | `haaarrr/providers/openrouter.py` | `to_openai_tools`, `to_openai_messages`, `build_request_body`: internal typed blocks → Chat Completions JSON | 6 |
| 1.2c | `haaarrr/providers/openrouter.py` | `events_from_openai_stream`: text deltas, fragment assembly for streamed tool calls, stop-reason mapping, usage/cost, errors as events, `_parse_error` for bad tool JSON | 11 (shared with 1.2d) |
| 1.2d | `haaarrr/providers/openrouter.py` | `OpenRouterProvider.stream`: POST + SSE, auth/attribution headers, non-200 and network errors as error events, abort signal | 11 (shared with 1.2c) |
| 1.3a | `haaarrr/agent/loop.py` | `execute_tool_call`: never raises; unknown tool, parse error, required fields, permission gate, tool exceptions all become `is_error` results | 6 |
| 1.3b | `haaarrr/agent/loop.py` | `run_turn`: the agent loop — stream, append, run tools, batch results in one user message, usage accumulation, stop reasons, `max_iterations`, callbacks | 10 |
| 2.5 | `haaarrr/agent/loop.py` | Abort handling inside `run_turn` (done early, because it lives there): pre-call and pre-tool checks, interrupted results for pending calls, `aborted` vs `error` | 3 |
| 1.1b | `haaarrr/cli.py` | `main`: arg errors/help/exit codes, dotenv + config, key check, provider/registry/context, system prompt, permission-gate selection, headless vs REPL wiring | none (manual) |
| 1.4b | `haaarrr/agent/system_prompt.py` | `build_system_prompt`: base prompt, `<env>` section (cwd, platform, date, tools), optional `<project_instructions>` | 4 |
| 1.5a | `haaarrr/tools/paths.py` | `resolve_in_cwd`: resolved-path jail; rejects `..`, absolute escapes and prefix tricks like `/proj-evil` | 9 |
| 1.5b | `haaarrr/tools/read_file.py` | `read_file`: numbered lines, offset/limit, continuation footer, records absolute path in `ctx.read_files` | 5 |
| 1.5c | `haaarrr/tools/list_files.py` | `list_files`: glob, ignored dirs, cwd-relative sorted output, 500-file cap with footer | 4 |
| 1.5d | `haaarrr/tools/bash.py` | `bash`: subprocess with cwd, stdout then stderr, non-zero exit reported not raised | 5 |
| 2.3a | `haaarrr/tools/truncate.py` | `truncate_middle`: keep head and tail, cut the middle with a marker | 3 |
| 2.3b | `haaarrr/tools/bash.py` | Timeout and abort: own process group, SIGKILL the group, partial-output handling, truncation | 3 |
| 1.6 | `haaarrr/ui/repl.py` | `start_repl`: input loop, streaming text/thinking, tool start/end lines, `/clear`, `/exit`, slash commands, per-turn abort signal, usage footer | 0 (manual) |
| 2.1a | `haaarrr/tools/write_file.py` | `write_file`: parent dirs, read-before-overwrite guard, records the write, byte count | 4 |
| 2.1b | `haaarrr/tools/edit_file.py` | `edit_file`: read-before-edit, unique exact match, `replace_all`, literal replacement, clear errors | 5 |
| 2.2 | `haaarrr/tools/grep.py` | `grep`: ripgrep wrapper with `--`, `-i`, globs; no-match vs error exit codes; missing `rg` → `ToolError`; output cap | 5 |
| 2.4a | `haaarrr/permissions.py` | `subject_of`: command for bash, path for file tools, pattern for grep | 1 |
| 2.4b | `haaarrr/permissions.py` | `match_pattern`: whole-string match, `*` crosses newlines, everything else literal | 4 |
| 2.4c | `haaarrr/permissions.py` | `evaluate`: matching rules, deny > allow > ask, read-only default allow | 5 |
| 2.4d | `haaarrr/permissions.py` | `PermissionChecker.check`: prompt on ask, `once`/`always`/`deny`, `always` appends an exact rule, no prompt → deny | 4 |
| 2.4e | `haaarrr/ui/repl.py` | `ask_permission`: show the call, read `y/a/n` off the event loop, EOF denies | 0 (manual) |

**113 passing** = 1.1a 3 + 1.2 (12 + 6 + 11) + 1.3 (6 + 10) + 2.5 3 + given `test_5_5` 1 + 1.4b 4 + 1.5 (9 + 5 + 4 + 5) + 2.3 (3 + 3) + 2.1 (4 + 5) + 2.2 5 + 2.4 (1 + 4 + 5 + 4).

### Manual checks for 1.1b

```
python -m haaarrr --help        → usage, exit 0
python -m haaarrr --wat         → "error: Unknown option: --wat" + help, exit 2
python -m haaarrr -p "hi"       → "Set OPENROUTER_API_KEY ...", exit 1
```

### Decisions and deviations recorded so far

- **1.1b is stage-1 wiring, not the final wiring.** It does not use `app.build_stack` yet (stages 5–11 are stubs). Sessions are absent: `-c`/`-r` are parsed but ignored, `history` starts empty.
- **`project_instructions=None`** is passed to `build_system_prompt` for now. The hint says to call `load_project_instructions(cwd)`, but that is TODO(4.3) and would crash the CLI; wire it in when stage 4.3 is done.
- **Stage-5 CLI flags are not parsed yet** (`--mode`, `--permissions`, `--max-cost`, `--workflow`, `--explain`). `tests/test_cli.py::test_5_cli_new_flags` and `test_5_cli_new_flag_errors` fail by design; implement them at stage 5.
- **3.1/3.2 are untouched.** `to_openai_messages` currently skips thinking blocks and `build_request_body` has no `cache_control` or `reasoning`; the four `test_openrouter.py` 3.x tests stay red until those stages.
- **2.5 was implemented early** inside `run_turn` because abort semantics cannot be bolted on cleanly later.
- **2.3 was implemented early** (`truncate_middle`, bash timeout/abort) because 1.5d depends on both: bash output must be capped and a hung command must be killable.
- **1.6 is written but has not had a live run yet.** It has no automated tests; exercising it needs an `OPENROUTER_API_KEY` (no `.env` exists yet). The permission dependencies (`2.4d`/`2.4e`) are now implemented, so it is ready for a manual pass.

## Remaining

Stage test totals (scaffold), for planning:

| Stage | Tests |
|---|---|
| 1. Minimal loop | 74 |
| 2. Coding agent | 37 |
| 3. Providers and cost | 23 |
| 4. Context | 19 |
| 5. Modes and autonomy | 25 |
| 6. Interpretability | 13 |
| 7. Routing | 8 |
| 8. Workflows | 15 |
| 9. Subagents | 11 |
| 10. Efficiency | 13 |
| 11. Skills | 12 |
| Integration (`test_app.py`) | 5 |

### Next, in order

Stage 2 is implemented. Before more code, do the first **live** run (this is the stage 2 "done when"):

1. Create `.env` with `OPENROUTER_API_KEY=...` from `openrouter.ai/keys`.
2. Read-only smoke test (headless allows read tools): `.venv/bin/python -m haaarrr -p "Read README.md and list the tools in one line"`.
3. Write-capable smoke test: `.venv/bin/python -m haaarrr -p "add a short docstring to haaarrr/tools/truncate.py, then run pytest -k 2_3a" --yolo`.
4. Interactive: `.venv/bin/python -m haaarrr`, then try a small edit and answer the permission prompt.

Then continue the roadmap:

5. **Stage 3** — `3.1` prompt caching (`cache_control` for `anthropic/*`), `3.2` reasoning (`reasoning` request field, streamed `reasoning_details` → thinking block, sent back unchanged), optional `3.3a–d` Anthropic Messages adapter.
6. **Stage 4** — `4.1` JSONL sessions (`-c`/`-r`), `4.2` compaction, `4.3` `AGENTS.md` loading (then wire it into `main` in place of `project_instructions=None`).
7. **Stage 5** — implement `LeveledChecker`/`level_decision` and `safety.classify_command`, add the stage-5 CLI flags, and replace the stage-1 `main` wiring with `app.build_stack`. From there, stages 6–11 follow `docs/ROADMAP.md`.

### Dependencies worth remembering

- `1.6` (REPL) is written but cannot be exercised until `2.4d` (permission check) and `2.4e` (permission prompt) are implemented, and a key is configured.
- `2.4` is implemented, so headless runs no longer die on a permission stub. Note that headless mode still **denies** "ask" decisions by design; use `--yolo` for the first live tests.
- `4.3` is the missing half of `1.1b`'s system prompt; `4.1` is the missing half of session flags.
- Stage 5 extends code written in stages 1–2 (`cli.py`, `permissions.py`, `modes.py`, `ui/*`), so keep those edits additive.

## Conventions and gotchas

- **The tests are the specification.** They use fixtures and `FakeProvider`/`EchoProvider` (see `tests/helpers.py`), so everything runs offline and deterministically.
- **`-k` collisions:** `-k "1_1a"` also matches `test_11_1a`; use `-k "1_1a and not 11_1a"` or `-k "test_1_1a"`.
- **Run one section at a time.** A full `pytest` failing 203 times is expected at this stage, not a regression.
- **`mypy --strict`** must stay clean after every change: `.venv/bin/mypy haaarrr tests`.
- **Provider contract:** `stream()` and `run_turn` never raise to the caller; failures are events/results.
- **Protocol invariant:** all tool results for one assistant message go in one user message, in call order.
- **Commit style:** one short line, no body, no trailers, no attribution. Commit after each green section.
- **Never commit** `.env`, `.venv`, caches, `node_modules`; `.gitignore` already covers these. The private answer key is a separate directory and is not part of this repo.

## Housekeeping still open

- Repo is **private**; decide whether to make it public (README is ready).
- **No `LICENSE`** — MIT is the suggested default; README says "Not set yet".
- **No demo GIF** — record one after stage 1 works end to end.
- Optional: add CI (GitHub Actions running `pytest` + `mypy`) once the suite is closer to green.
