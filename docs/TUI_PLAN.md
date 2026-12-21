# TUI

Status: **core TUI implemented.** The Textual app lives in `haaarrr/ui/tui/`, has 20 pilot tests in `tests/test_tui.py`, and launches by default on a TTY (`--tui` forces it, `--plain` keeps the ANSI REPL). The original design plan is kept below for reference; remaining ideas are listed at the bottom.

## Recommendation

Use **Textual** (same Rich ecosystem, async-native, testable with `App.run_test()` / `Pilot`). Implemented with `textual>=8.0` in `pyproject.toml`.

## Implemented

- App shell: header, clean main chat column (scrollable transcript + multiline composer), right sidebar with **Files** and the **Workflow** log, compact status bar, clickable bottom **Usage**/**Activity** widgets, footer.
- Streaming transcript: throttled markdown assistant replies plus user and slash-command response cards; streamed thinking lives in the Workflow log.
- Tool cards: running/done/error state, `describe_tool_call` descriptions, `summarize_result` summaries, short result preview, edit/write diff preview.
- Permission modal: `y` allow once, `a` always allow (persisted through existing approval store), `n`/Esc deny; wired through `PermissionBridge` into `LeveledChecker`.
- Composer keys/history: Enter send, Shift+Enter newline, Up/Down input history at the first/last line, Tab slash-command/skill completion, Ctrl+C abort/clear, Ctrl+D quit.
- Status bar: model, busy, mode, permissions, workflow, session id, local routing, sandbox, git checkpoints, attachment count; usage/context and live activity are compact bottom widgets.
- Right sidebar contains **Files** (collapsible directory tree with `▾`/`▸` indicators and `[R]`/`[W]`/`[E]` trace markers; click a directory to collapse/expand, click a file to open the tabbed viewer modal with syntax-highlighted code or rendered Markdown) and a dedicated **Workflow** scrolling panel.
- Main chat is kept clean: user/assistant replies only; tool cards/diffs/results, workflow steps, turn notices and streamed thinking go to the Workflow panel (slash-command responses remain in chat).
- Clickable bottom widgets show compact **Usage** (cost + context window) and **Activity** (active tools + active agents/subagents); clicking opens detailed modals. Activity detail includes an interactive boxed/connected agent/subagent diagram with hover/click task details.
- Viewer modal: multi-file session tabs (click/`[` `]`/`Ctrl+W`/×, tabs kept after close, duplicate basenames disambiguated), Quick Open (`Ctrl+P`), per-tab scroll/fold/search state, code folding via gutter `▾`/`▸` chevrons for Python AST blocks and brace languages, Outline dropdown for functions/classes/loops, in-file Find (`Ctrl+F`, `n`/`N`) and Go to line (`Ctrl+G`), wrap (`w`), line numbers (`l`), spacing zoom (`+`/`-`), reload (`r`), external editor launch (`o`), and syntax highlighting with Pygments.
- Detailed Activity modal combines the agent diagram/task pane with grouped Tools / Skills / Hooks sections; subagent nodes store their task prompt for hover/click inspection.
- Detailed Usage modal: input, output, total tokens, cache read, cache write, cost, budget spent/limit or token limit, and estimated context tokens/window percentage.
- Detailed Activity modal: interactive agent/subagent diagram/task pane plus active tool names, per-tool usage counts, pending/used/available skills, hooks on/off.
- `ReplOptions.agent_tree` passes the CLI subagent tree to the TUI; files panel tracks tool call paths and refreshes on tool finish.
- Slash commands dispatched only through the controller: `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`, `/skills`, `/attach`, `/detach`, `/compact`, `/clear`, `/sessions`, `/theme`, `/help`, `/exit`. Composer shows slash-command and skill-description hints and completes with Tab; `/skills` and `/help` list every skill with its description.
- `/help` modal (commands, skills with descriptions, keys, file interactions), `/sessions` keyboard-navigable picker modal (loads and resumes session history), controller resume support.
- Performance/robustness: throttled assistant Markdown rerender (~20fps), transcript block pruning (cap 200), transcript search (`Ctrl+F`), PageUp/PageDown scrolling, responsive sidebar hidden under 95 columns (`F2` toggles), dark/light themes (`/theme`, `F4`), centralized controller activity state + `StateChanged` observer.
- Keyboard/session polish: multiline input history at first/last line, session picker arrows + Enter, search modal.
- Turn controller keeps parity with plain REPL: forced workflows, auto compaction, hooks, pending attachments/skills, overflow compact + retry, budget stop, session persistence, abort signal.
- CLI flags `--tui` / `--plain`; automatic TUI launch on interactive TTY, plain fallback for non-TTY/pipes.
- 20 Textual `Pilot` tests with FakeProvider, covering boot/status/slash/help, streaming/tool diff cards and workflow-log separation, permission modal allow/deny/always, checkpoint undo, attachments/skills, workflows/budget, session persistence/resume/picker + keyboard navigation, Ctrl+C abort and composer history/newline, collapsible tree + tabbed viewer (multi-tab, quick open, folding, outline, search, wrap/zoom, reload/external), bottom usage/activity widgets + activity diagram hover/click task details, thinking in workflow log, `/skills` + completion, theme/responsive layout, render throttling, transcript pruning/search/page scroll.
- Existing plain REPL/headless tests remain green (319 total).

## Target layout

```text
┌ haaarrr ─────────────────────────────────────────────────────────────────────┐
│ Transcript (clean conversation)            │ Files                             │
│  user bubble                               │  collapsible project tree        │
│  assistant markdown                        │  [R]/[W]/[E] trace markers       │
│                                            │ Workflow                          │
│                                            │  ▶ prompt                         │
│                                            │  tool cards, diffs, results      │
│                                            │  workflow steps/notices          │
│                                            │  streamed thinking               │
├────────────────────────────────────────────┴──────────────────────────────────┤
│ > composer (multiline, history, slash completion, attachments)                 │
├──────────────────────────────────────────────────────────────────────────────┤
│ status: model · mode · permissions · workflow · session · routing/sandbox/git   │
│ Usage: cost + context  │  Activity: active tools + active agents/subagents     │
└──────────────────────────────────────────────────────────────────────────────┘
```

Clicking the bottom Usage/Activity widgets opens detailed modals. The Activity modal shows a boxed, connected agent/subagent diagram with hover/click task details. Other modals cover permission approval, session picking, file viewing/quick open, transcript search and help/keybindings.

## Core features

1. **Clean streaming transcript**
   - user/assistant messages with throttled markdown rerender
   - slash-command responses remain in chat; operational output does not
2. **Workflow log**
   - tool cards created on `on_tool_start`, updated on `on_tool_end`
   - plain-English `describe_tool_call` / `summarize_result`, diffs and result previews
   - workflow steps, turn notices, budget/abort/compaction messages and streamed thinking
   - prompt headers per turn and bounded pruning
3. **Permission modal**
   - allow once / always allow / deny
   - works through existing `LeveledChecker` prompt callback via an `asyncio.Future`
4. **Composer**
   - Enter sends, Shift+Enter newline, multiline input history, Tab slash-command/skill completion
   - Ctrl-C aborts active turn using existing abort signal; Ctrl-D quits
5. **Status bar, sidebar and bottom widgets**
   - compact status bar: model/provider, busy, mode, permissions, workflow, session id, local routing, sandbox, git checkpoints, attachments
   - sidebar **Files**: bounded collapsible tree with read/write/edit trace markers
   - sidebar **Workflow**: dedicated scrolling activity log
   - bottom **Usage** chip: cost + context; clicking opens detailed usage modal
   - bottom **Activity** chip: active tools + active agents/subagents; clicking opens detailed modal with agent diagram
6. **Slash commands/sessions**
   - controller dispatches `/mode`, `/permissions`, `/undo`, `/workflow`, `/skill`, `/skills`, `/attach`, `/detach`, `/compact`, `/clear`, `/sessions`, `/theme`, `/help`, `/exit`
   - session picker using existing `SessionStore.list/load`
   - preserve JSONL persistence and compaction entries
7. **Workflows/compaction/recovery**
   - shared `TuiController` keeps parity with the plain REPL
   - forced workflows, token-budget compaction, overflow retry, budget stop, git checkpoints, pending attachments/skills, hooks
8. **Attachments**
   - pending attachment list before send; build messages with `build_user_message`

## Files (implemented)

```text
haaarrr/ui/tui/
  __init__.py        # async run_tui(opts: ReplOptions)
  app.py             # TuiApp, messages, workers, permission bridge, keybindings
  widgets.py         # Transcript, UserBlock, SystemBlock, AssistantBlock, ToolCard, StatusBar, Composer
  panels.py          # FilesPanel, WorkflowLog, UsageChip/ActivityChip + detailed UsagePanel/ActivityPanel
  agents_view.py     # interactive AgentCard/AgentDiagram with hover/click task pane
  modals.py          # PermissionModal, SessionPickerModal, SearchModal, HelpModal (+ viewer re-exports)
  file_viewer.py     # tabbed FileViewerModal, foldable CodeView, tab chips, QuickOpenModal
  viewer.py          # file loading, Pygments highlighting, folding/outline models, external open
  controller.py      # TurnOutcome, SlashOutcome, ActivityState, TuiController
  theme.py           # semantic dark/light palettes + Textual theme registration
  widgets.py         # throttled transcript blocks, composer, status bar, slash hints
tests/test_tui.py    # 20 Textual Pilot tests with FakeProvider
```

Changes elsewhere:
- `pyproject.toml`: `textual>=8.0` dependency and `haaarrr.ui.tui` package.
- `haaarrr/ui/repl.py`: `PermissionBridge`, `ReplOptions.permission_bridge`, `ReplOptions.agent_tree`.
- `haaarrr/cli.py`: `--tui` / `--plain`; TUI default when interactive TTY; async `run_tui` launch; bridge used for checker prompt in TUI mode.
- Documentation updated in README/PROGRESS/ARCHITECTURE/DESIGN/CONFIG/ROADMAP.

## Event integration

- `run_turn` executes in a Textual worker so UI remains responsive.
- `LoopCallbacks` bridge posts messages to widgets:
  - `on_event` → stream assistant text to chat; thinking deltas to the Workflow log
  - `on_tool_start` → create a Workflow-log tool card
  - `on_tool_end` → update result/diff/status in the Workflow log
  - `on_message` → existing session persistence
- Permission callback awaits a future resolved by `PermissionModal`.
- Cancel/abort reuses existing `asyncio.Event` + `agent.ctx.signal`.

## Follow-up ideas (not yet implemented)

- Workflow flow-chart modal/panel using `ui/flow.py` + `WORKFLOW_STEPS`.
- Dedicated visual skill picker modal (slash hints + Tab completion and `/skills` descriptions are implemented).
- Optional demo GIF.
- Already implemented: collapsible Files tree + tabbed/foldable file viewer, clean chat + dedicated Workflow log, clickable bottom Usage/Activity widgets with detailed modals, diagrammatic agent/subagent view with hover/click tasks, slash hints/completion, transcript search/pruning, responsive layout, dark/light themes, keyboard session picker, permission/help/session/search/file/quick-open modals.

## Implemented tests

`tests/test_tui.py` covers:
- boot/status values, slash commands, bottom usage/activity chips and `/help` modal
- streamed assistant text, tool card/diff rendering, Workflow-log separation and streamed thinking placement
- permission allow once / always (approval persisted) / deny
- `/undo` with checkpointed file write
- attachments and pending skill applied to message blocks
- forced workflow output/steps, workflow-log placement and budget stop warning
- session persistence, `/sessions` picker resume, history reload and keyboard picker navigation
- Ctrl+C abort of an active turn and composer history/Shift+Enter newline
- collapsible file tree plus tabbed viewer: multi-file tabs, Quick Open, folding, outline jumps, in-file search, go-to-line, wrap/line-number/spacing controls, reload and external open
- clickable Usage/Activity widgets, detailed modals and hover/click agent task details
- `/skills` listings and Tab completion hints
- theme switching, responsive sidebar behaviour, throttled Markdown rendering
- transcript pruning, transcript search and PageUp/PageDown scrolling
