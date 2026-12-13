# Progress log

Last updated: 2026-12-13.

This file exists so a new session — human or agent — can resume without re-reading the conversation. It records what is implemented, what is not, the decisions made along the way, and the next concrete steps. [docs/ROADMAP.md](ROADMAP.md) remains the master order; this file records progress against it.

## Where things stand

- **Repo:** `github.com/AarrushDhumale/haaarrrness` (private), branch `main`, clean tree.
- **Latest commit:** `c339461` — *Implement tool execution and agent loop*.
- **Template vs implementation:** the scaffold (all 102 stubs, 255 tests, wiring, docs) is complete. Implementation of the stubs has started: **52 of 255 tests pass**, 203 fail with `TODO(x.y)`.
- **Answer key:** a complete private implementation lives outside this repo at `../haaarrr-answer-key` (255/255, `mypy` clean). It is a reference for unblocking, not for bulk copying, and it must never be pushed to this repo.

### Setup and commands

```bash
cd /home/aarrush/personal/projects/haaarrr
.venv/bin/pytest -q                    # 52 passed, 203 failed (current state)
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

**52 passing** = 3 + 12 + 6 + 11 + 16 + 3 + 1 (the given `/help` dispatcher test `test_5_5`).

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

1. **1.4b** — `build_system_prompt` in `agent/system_prompt.py`: base prompt, `<env>` section (cwd, platform, date, tool names), optional project instructions. Small, testable offline. `pytest -k "1_4"`.
2. **1.5a** — `tools/paths.py::resolve_in_cwd`: path jail using resolved `Path`, not string prefixes.
3. **1.5b** — `tools/read_file.py`: line numbers, caps, record reads in `ctx.read_files` (the write guard depends on this).
4. **1.5c** — `tools/list_files.py`: recursive, sorted, ignores junk dirs, caps output.
5. **1.5d** — `tools/bash.py`: run, capture stdout/stderr, non-zero exit reported not raised.
6. **1.6** — `ui/repl.py::start_repl`: input loop, streaming callbacks, `/clear`, `/exit`, per-turn abort signal.
7. Then stage 2 in roadmap order: `2.1a/b` write/edit guards, `2.2` ripgrep wrapper, `2.3a` truncation, `2.4a–e` permission rules + prompt.
8. Stages 3–11 follow `docs/ROADMAP.md`. When stage 5 is reached, extend `parse_args` and replace the stage-1 `main` wiring with `app.build_stack`.

### Dependencies worth remembering

- `1.6` and the REPL only work once `1.3b`, `1.4b`, and the tools are in place.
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
