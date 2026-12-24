# Full-screen interface

The full-screen interface (TUI) starts by default in an interactive terminal. It uses [Textual](https://textual.textualize.io/). To use the plain interface, add the `--plain` flag.

## Layout

```text
┌ haaarrr ───────────────────────────────────────────────────────────┐
│ Conversation                          │ Git                        │
│  wordmark when empty                  │  repository, branch, count │
│  your messages                        │ Files                      │
│  agent replies                        │  project tree              │
│                                       │ Workflow                   │
│                                       │  tools, diffs, notices     │
├───────────────────────────────────────┴────────────────────────────┤
│ > message box                                                      │
├────────────────────────────────────────────────────────────────────┤
│ status │ Usage: cost and context │ Activity: tools and agents      │
└────────────────────────────────────────────────────────────────────┘
```

- The conversation shows the haaarrr wordmark when it is empty. The wordmark stays while only system notices are present and goes away at the first user or agent message.
- **Git** shows the repository name, the current branch and the number of changed files. A detached branch has the `@shortsha` form, and a clean tree shows `clean`.
- **Files** shows the project tree. The marks `[R]`, `[W]` and `[E]` show read, written and edited files. A long row is clipped to one line with `…`, so each row opens or collapses the correct item.
- **Workflow** shows tool calls, differences, results, workflow steps, notices and reasoning text.
- Select **Usage** to see tokens, cache, cost, budget and context.
- Select **Activity** to see tools, skills, hooks and a diagram of agents. Select an agent to see its task.

Startup notices from the CLI show as system notices in the conversation. They do not use the error color.

![Usage window with tokens and cost](images/usage.png)

The sidebar is hidden when the terminal has fewer than 95 columns.

## Keys

| Key | Function |
|---|---|
| Enter | Send the message. |
| Shift+Enter | Add a new line. |
| Up, Down | Show earlier messages from the first or last line. |
| Tab | Complete a command or a skill name. |
| Ctrl+C | Stop the current task, or clear the message box. |
| Ctrl+D | Quit. |
| Ctrl+S | Open the session list. |
| Ctrl+F | Search the conversation. |
| PageUp, PageDown | Scroll the conversation. |
| F1 | Open the command palette. |
| F2 | Show or hide the sidebar. |
| F4 | Change the theme. |

Type `/help` to see all commands and skills.

## Permission requests

A window opens when the agent needs approval.

![A permission request for a file edit](images/permission.png)

| Key | Function |
|---|---|
| `y` | Allow the action one time. |
| `a` | Always allow this action. |
| `n` or Esc | Deny the action. |

## File viewer

![File viewer with a Python file](images/viewer.png)

Select a file in **Files** to open it. The viewer keeps each file in a tab. It shows code with colors and shows Markdown as formatted text.

| Key | Function |
|---|---|
| Ctrl+P | Find and open a file. |
| Ctrl+F, then `n` or `N` | Find text, then go to the next or previous result. |
| Ctrl+G | Go to a line. |
| `[`, `]` | Go to the previous or next tab. |
| Ctrl+W or `x` | Close the tab. |
| `w` | Turn line wrapping on or off. |
| `l` | Turn line numbers on or off. |
| `+`, `-` | Change the spacing. |
| `r` | Load the file again. |
| `o` | Open the file in an external editor. |
| Esc or `q` | Close the viewer. |

You can fold functions and loops with the marks in the margin. Use the **Jump to symbol** list to go to a function or class.

The left margin also shows git line status in the working tree: a green `▎` for an added line, a blue `▎` for a changed line and a red `▾` for a deleted line. Added and changed lines have a faint background tint. The status line shows `git +added ~changed -deleted` when the file has changes. Reload the file with `r` to update the marks.

For the theme and editor settings, refer to [CONFIG.md](CONFIG.md#interface-settings).

## Source files

| File | Function |
|---|---|
| `app.py` | Application, events and key bindings |
| `controller.py` | Turns, commands, compaction, sessions and budget |
| `widgets.py` | Conversation blocks, message box and status bar |
| `panels.py` | Git, Files, Workflow, Usage and Activity panels |
| `banner.py` | Wordmark for an empty conversation |
| `git_status.py` | Repository, branch and line status from git |
| `agents_view.py` | Agent diagram |
| `modals.py` | Permission, session, search and help windows |
| `file_viewer.py`, `viewer.py` | File viewer and file processing |
| `theme.py` | Colors |

The files are in `haaarrr/ui/tui/`. The tests are in `tests/test_tui.py` and `tests/test_git_status.py`.
