# Progress log

Last updated: 2026-12-13.

This file exists so a new session — human or agent — can resume without re-reading the conversation. It records what is implemented, what is not, the decisions made along the way, and the next concrete steps. [docs/ROADMAP.md](ROADMAP.md) remains the master order; this file records progress against it.

## Where things stand

- **Repo:** `github.com/AarrushDhumale/haaarrrness` (private), branch `main`, clean tree.
- **Latest commit:** `99ca5ad` — *Implement write, edit, and grep tools*.
- **Template vs implementation:** the scaffold (all 102 stubs, 255 tests, wiring, docs) is complete. Implementation of the stubs has started: **99 of 255 tests pass**, 156 fail with `TODO(x.y)`. **Stages 1 and the tool layer of stage 2 are implemented.**
- **Answer key:** a complete private implementation lives outside this repo at `../haaarrr-answer-key` (255/255, `mypy` clean). It is a reference for unblocking, not for bulk copying, and it must never be pushed to this repo.

### Setup and commands

```bash
cd /home/aarrush/personal/projects/haaarrr
.venv/bin/pytest -q                    # 99 passed, 156 failed (current state)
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

**99 passing** = 1.1a 3 + 1.2 (12 + 6 + 11) + 1.3 (6 + 10) + 2.5 3 + given `test_5_5` 1 + 1.4b 4 + 1.5 (9 + 5 + 4 + 5) + 2.3 (3 + 3) + 2.1 (4 + 5) + 2.2 5.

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
- **1.6 is written but not yet exercised.** It has no automated tests, and a real run needs `2.4d`/`2.4e` (permission checks + prompt, currently stubs) and an `OPENROUTER_API_KEY`. Verify by hand once stage 2 lands.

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

Stage 1 is complete; the tool layer of stage 2 is done. Continue with the rest of stage 2:

1. **2.4a** — `permissions.py::subject_of`: what a rule pattern matches (bash command, file path, grep pattern).
2. **2.4b** — `match_pattern`: `*`-only glob, whole subject, literal everything else.
3. **2.4c** — `evaluate`: rule precedence (deny wins), read-only default allow, everything else ask.
4. **2.4d** — `PermissionChecker.check`: ask → prompt → once/always/deny; no prompt means deny (headless).
5. **2.4e** — `ui/repl.py::ask_permission`: print the call, read `y/a/n` in a thread, EOF denies.
6. Then verify by hand: `python -m haaarrr -p "..."` with a key, and the REPL. This is the stage 2 "done when": ask it to add a flag, update tests, run them, and fix failures.
7. Then stage 3 (`3.1` caching, `3.2` reasoning, optional `3.3` Anthropic adapter) and stage 4 (sessions, compaction, `AGENTS.md` — where `1.1b`'s `project_instructions=None` gets wired up).

### Dependencies worth remembering

- `1.6` (REPL) is written but cannot be exercised until `2.4d` (permission check) and `2.4e` (permission prompt) are implemented, and a key is configured.
- `2.4` (permissions) is required for a usable headless run: `main` installs `PermissionChecker()`, which currently raises until `2.4d` exists.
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
