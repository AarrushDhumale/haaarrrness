# TUI plan

Status: **planned, not implemented yet.** The current interactive interface is the plain ANSI REPL in `haaarrr/ui/repl.py`.

## Recommendation

Use **Textual** (same Rich ecosystem, async-native, testable with `App.run_test()` / `Pilot`). This adds one dependency: `textual` in `pyproject.toml` (currently only `httpx` and `rich` are installed).

## Target layout

```text
┌ haaarrr ──────────────────────────────── model · mode · permissions · session ┐
│ Transcript (scrollable)                                                       │
│  user bubble                                                                  │
│  assistant markdown / streaming text / collapsible thinking                   │
│  tool cards: name, plain-English description, running/done/error, preview     │
├──────────────────────────────────────────────────────────────────────────────┤
│ > composer (multiline, history, slash commands, attach)                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ status: model · tokens/cache/cost/budget · mode · permissions · workflow ·    │
│         sandbox · git/worktree · local routing · attachment count             │
└──────────────────────────────────────────────────────────────────────────────┘
```

Modals/side panels for permission approval, session picker, help/keybindings, skill picker, workflow flow chart, and agent tree.

## Core features

1. **Streaming transcript**
   - user/assistant messages, markdown, dim thinking blocks
   - incremental text updates with throttled markdown rerender
2. **Tool cards**
   - created on `on_tool_start`, updated on `on_tool_end`
   - plain-English `describe_tool_call` / `summarize_result`
   - unified diff view for `edit_file` / `write_file`
   - bash exit/timeout/error status
3. **Permission modal**
   - allow once / always allow / deny
   - queued pending requests
   - works through existing `LeveledChecker` prompt callback via an `asyncio.Future`
4. **Composer**
   - Enter sends, Shift+Enter newline, input history, slash command autocomplete
   - Ctrl-C aborts active turn using existing abort signal; Ctrl-D quits
5. **Status bar**
   - model/provider, mode, permissions, workflow override, session id
   - token/cache/cost/budget status
   - local routing availability/tier, sandbox mode, git worktree/checkpoint state
6. **Slash commands/sessions**
   - reuse `handle_slash` for `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`, `/attach`, `/detach`, `/compact`, `/clear`, `/help`, `/exit`
   - session picker using existing `SessionStore.list/load`
   - preserve JSONL persistence and compaction entries
7. **Workflows/compaction/recovery**
   - extract shared turn logic from `repl.py` into a controller reused by TUI and plain REPL
   - keep forced workflow, token-budget compaction, overflow retry, budget stop, git checkpoints, pending attachments/skills, hooks
8. **Attachments**
   - pending attachment list before send; build messages with `build_user_message`

## Proposed files

```text
haaarrr/ui/tui/
  __init__.py        # run_tui(opts: ReplOptions)
  app.py             # Textual App, layout, workers, keybindings
  widgets.py         # Transcript, AssistantBlock, ToolCard, DiffView, StatusBar, Composer
  modals.py          # PermissionModal, SessionPicker, HelpModal, SkillPicker
  controller.py      # shared turn/slash/compaction/session/budget logic
tests/test_tui.py    # Textual Pilot tests with FakeProvider
```

Changes elsewhere:
- `pyproject.toml`: add `textual` dependency.
- `haaarrr/cli.py`: add `--tui` / `--plain` flags; likely default TUI on TTY with plain REPL fallback when non-TTY, or opt-in `--tui` first.
- `docs/README/PROGRESS/ARCHITECTURE`: update once implemented.

## Event integration

- `run_turn` executes in a Textual worker so UI remains responsive.
- `LoopCallbacks` bridge posts messages to widgets:
  - `on_event` → stream text/thinking updates
  - `on_tool_start` → create tool card
  - `on_tool_end` → update result/diff/status
  - `on_message` → existing session persistence
- Permission callback awaits a future resolved by `PermissionModal`.
- Cancel/abort reuses existing `asyncio.Event` + `agent.ctx.signal`.

## Implementation phases

1. **Foundation:** add Textual, create controller + app shell, transcript, composer, status bar, streaming worker, CLI flags, pilot smoke test.
2. **Safety/interactions:** permission modal queue, Ctrl-C abort, input history, slash commands, attachments/skills, session persistence/resume picker.
3. **Rich output:** tool cards, diff view, markdown/thinking streaming, budget/routing/sandbox/git status.
4. **Panels/polish:** session/help/skill modals, workflow/agent-tree modals, resize handling, error banners, docs, live smoke.

## Test plan

Use `App.run_test()` with `FakeProvider`:
- boot/status values
- streamed assistant text
- tool card running → done/error
- permission allow once / always / deny and approval persistence
- slash commands/status updates (`/mode`, `/permissions`, `/workflow`, `/skill`)
- Ctrl-C abort
- `/undo` with checkpointed file write
- `/attach` pending and message blocks
- session persistence after turn
- budget limit warnings/stop
- keep existing plain REPL tests green; `mypy haaarrr tests` clean.

## Open decisions before implementation

1. Approve adding `textual` dependency.
2. Default launch: TUI automatically on TTY with `--plain` fallback (recommended) vs opt-in `--tui` first.
3. First milestone scope: Phase 1–3 together or minimal shell first.
4. Theme: dark/nord-ish default matching the existing terminal theme.
