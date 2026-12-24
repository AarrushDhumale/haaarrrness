# Changelog

This file records the changes that users and contributors can see.

## Unreleased

### Added

- MIT License, contribution guide, security policy and code of conduct.
- Issue templates, a pull request template and automatic tests on GitHub.
- A guide to extensions and a study guide.
- A Git panel in the TUI sidebar shows the repository, branch and changed-file count.
- The file viewer marks added, changed and deleted working-tree lines and shows a git change count.
- An empty conversation shows the haaarrr wordmark until the first user or agent message.

### Changed

- The documents use Simplified Technical English.
- `repo_map` and `search_symbols` run without approval, because they only read files.
- Saved approvals are now in `~/.haaarrr/approvals/`. haaarrr ignores `.haaarrr/approvals.json`.
- TUI startup notices show as system notices, not errors.

### Security

- A project `.env` file can set only a list of safe keys. Set other variables in your shell.
- haaarrr ignores `allow` rules in a project `.haaarrr/permissions.json`.
- The repository map does not follow a file link that goes out of the project.

### Fixed

- Reply text and reasoning text before and after a tool call are no longer joined.
- The usage window, the activity window and the file viewer no longer show a heading two times.
- Subagents have no `local` or `remote` label when no local model is configured.
- Long file tree rows stay on one line, so a click opens the correct file or directory.
- A startup notice no longer hides the wordmark in an empty conversation.

## 0.1.0

### Added

- Agent loop, streaming providers for OpenRouter and Anthropic, and file, search and shell tools.
- Permission rules and levels, undo, git checkpoints, worktrees and an optional shell sandbox.
- Sessions, context compaction, model routing, workflows, subagents and skills.
- MCP stdio client, hooks, attachments, repository map and evaluation runner.
- Full-screen terminal interface with a file viewer, a workflow log and an agent diagram.
