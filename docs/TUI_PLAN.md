# TUI

Status: **core TUI implemented.** The Textual app lives in `haaarrr/ui/tui/`, has 9 pilot tests in `tests/test_tui.py`, and launches by default on a TTY (`--tui` forces it, `--plain` keeps the ANSI REPL). The original design plan is kept below for reference; remaining ideas are listed at the bottom.

## Recommendation

Use **Textual** (same Rich ecosystem, async-native, testable with `App.run_test()` / `Pilot`). Implemented with `textual>=8.0` in `pyproject.toml`.

## Implemented

- App shell: header, main chat column (scrollable transcript + multiline composer), right sidebar with three vertical panels (**Files**, **Usage**, **Activity**), compact status bar, footer.
- Streaming transcript: markdown assistant replies, dim collapsible-style thinking text, user/system/error cards.
- Tool cards: running/done/error state, `describe_tool_call` descriptions, `summarize_result` summaries, short result preview, edit/write diff preview.
- Permission modal: `y` allow once, `a` always allow (persisted through existing approval store), `n`/Esc deny; wired through `PermissionBridge` into `LeveledChecker`.
- Composer keys/history: Enter send, Shift+Enter newline, Up/Down input history for single-line text, Ctrl+C abort/clear, Ctrl+D quit.
- Status bar: model, busy, mode, permissions, workflow, session id, local routing, sandbox, git checkpoints, attachment count (usage/cost moved to sidebar).
- Sidebar **Files** panel (`panels.py`): bounded project tree (ignored build/dependency/hidden dirs, depth/entry cap) with green `[R]`/`[W]`/`[E]` trace markers for read/write/edit tool calls; tree refreshes after tool completion without cluttering the chat.
- Sidebar **Usage** panel: input, output, total tokens, cache read, cache write, cost, budget spent/limit or token limit, and estimated context tokens/window percentage.
- Sidebar **Activity** panel: main agent busy/idle, subagent tree (role/tier/status/cost), active tool names, per-tool usage counts, pending/used/available skills, hooks on/off.
- `ReplOptions.agent_tree` passes the CLI subagent tree to the TUI; files panel tracks tool call paths and refreshes on tool finish.
- Slash commands via controller: `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`, `/attach`, `/detach`, `/compact`, `/clear`, `/sessions`, `/help`, `/exit`.
- `/help` modal, `/sessions` session picker modal (loads and resumes session history), controller resume support.
- Turn controller keeps parity with plain REPL: forced workflows, auto compaction, hooks, pending attachments/skills, overflow compact + retry, budget stop, session persistence, abort signal.
- CLI flags `--tui` / `--plain`; automatic TUI launch on interactive TTY, plain fallback for non-TTY/pipes.
- 9 Textual `Pilot` tests with FakeProvider, covering boot/status/slash/help, streaming/tool diff cards, permission modal allow/deny/always, checkpoint undo, attachments/skills, workflows/budget, session persistence/resume/picker, Ctrl+C abort and composer history/newline.
- Existing plain REPL/headless tests remain green (307 total).

## Target layout

```text
┌ haaarrr ─────────────────────────────────────────────────────────────────────┐
│ Transcript (scrollable)                    │ Sidebar (small vertical panels)  │
│  user bubble                               │ Files                            │
│  assistant markdown / dim thinking          │  project tree with [R]/[W]/[E]   │
│  tool cards + diff previews                 │ Usage                            │
│                                            │  input/output/cache/cost/budget/ │
│                                            │  context                         │
│                                            │ Activity                         │
│                                            │  agents/subagents, tools, skills │
├────────────────────────────────────────────┴──────────────────────────────────┤
│ > composer (multiline, history, slash commands, attach)                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ status: model · mode · permissions · workflow · session · routing/sandbox/git  │
└──────────────────────────────────────────────────────────────────────────────┘
```

Modals for permission approval, session picker, and help/keybindings. The sidebar keeps file trace, usage, and activity out of the main conversation thread.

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
5. **Status bar and sidebar**
   - compact status bar: model/provider, busy, mode, permissions, workflow, session id, local routing, sandbox, git checkpoints, attachments
   - sidebar **Files**: bounded project tree with read/write/edit trace markers
   - sidebar **Usage**: input/output/total tokens, cache read/write, cost, budget, estimated context/window
   - sidebar **Activity**: main agent state, subagent tree, active/used tools, pending/used/available skills, hooks
6. **Slash commands/sessions**
   - reuse `handle_slash` for `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`, `/attach`, `/detach`, `/compact`, `/clear`, `/help`, `/exit`
   - session picker using existing `SessionStore.list/load`
   - preserve JSONL persistence and compaction entries
7. **Workflows/compaction/recovery**
   - extract shared turn logic from `repl.py` into a controller reused by TUI and plain REPL
   - keep forced workflow, token-budget compaction, overflow retry, budget stop, git checkpoints, pending attachments/skills, hooks
8. **Attachments**
   - pending attachment list before send; build messages with `build_user_message`

## Files (implemented)

```text
haaarrr/ui/tui/
  __init__.py        # async run_tui(opts: ReplOptions)
  app.py             # TuiApp, messages, workers, permission bridge, keybindings
  widgets.py         # Transcript, UserBlock, SystemBlock, AssistantBlock, ToolCard, StatusBar, Composer
  panels.py          # FilesPanel (project tree + trace markers), UsagePanel, ActivityPanel
  modals.py          # PermissionModal, SessionPickerModal, HelpModal
  controller.py      # TurnOutcome, TuiController (turn/slash/compaction/session/budget logic)
tests/test_tui.py    # 9 Textual Pilot tests with FakeProvider
```

Changes elsewhere:
- `pyproject.toml`: `textual>=8.0` dependency and `haaarrr.ui.tui` package.
- `haaarrr/ui/repl.py`: `PermissionBridge`, `ReplOptions.permission_bridge`, `ReplOptions.agent_tree`.
- `haaarrr/cli.py`: `--tui` / `--plain`; TUI default when interactive TTY; async `run_tui` launch; bridge used for checker prompt in TUI mode.
- Documentation updated in README/PROGRESS/ARCHITECTURE/DESIGN/CONFIG/ROADMAP.

## Event integration

- `run_turn` executes in a Textual worker so UI remains responsive.
- `LoopCallbacks` bridge posts messages to widgets:
  - `on_event` → stream text/thinking updates
  - `on_tool_start` → create tool card
  - `on_tool_end` → update result/diff/status
  - `on_message` → existing session persistence
- Permission callback awaits a future resolved by `PermissionModal`.
- Cancel/abort reuses existing `asyncio.Event` + `agent.ctx.signal`.

## Follow-up ideas (not yet implemented)

- Slash command autocomplete/suggestion bar in the composer.
- Workflow flow-chart modal/panel using `ui/flow.py` + `WORKFLOW_STEPS`.
- Dedicated skill picker modal (currently `/skill <name>`, `/help`, and Activity panel list skills).
- More advanced keyboard navigation/search in session picker and help.
- Small-terminal responsive layout fallback and configurable themes.
- Optional demo GIF.
- Already implemented: Files/Usage/Activity sidebar panels, subagent tree in Activity panel, permission/help/session modals.

## Implemented tests

`tests/test_tui.py` covers:
- boot/status values and slash commands/status updates/help modal
- streamed assistant text and tool card/diff rendering
- permission allow once / always (approval persisted) / deny
- `/undo` with checkpointed file write
- attachments and pending skill applied to message blocks
- forced workflow output/steps and budget stop warning
- session persistence, `/sessions` picker resume, history reload
- Ctrl+C abort of an active turn and composer history/Shift+Enter newline
