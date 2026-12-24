# Design decisions

Each section gives a decision, the reason for it and its disadvantage. For the structure, refer to [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Direct HTTP, no SDK

**Decision:** the providers use `httpx` and parse Server-Sent Events in this project.

**Reason:** you can see how streaming, tool-call parts and errors operate. This helps you to understand retry and caching.

**Disadvantage:** there is more code, and this project must correct provider differences.

## 2. Exact text replacement for edits

**Decision:** `edit_file` replaces exact text. The text must occur one time, and the agent must read the file first.

**Reason:** line numbers change, and models often make incorrect patches. An exact match gives a clear error that the model can correct. Special characters have no special function.

**Disadvantage:** an edit fails if the model copies spaces incorrectly.

## 3. Actions that you can reverse

**Decision:** rules and levels control which actions run. Checkpoints let you reverse file changes. An optional sandbox limits shell commands.

**Reason:** a model makes mistakes. A change that you can reverse is less dangerous than one that you cannot reverse.

**Disadvantage:** strict rules cause more approval requests. Checkpoints cannot reverse effects outside the project.

## 4. Errors are data

**Decision:** providers and tool execution return errors as values. They do not raise exceptions.

**Reason:** the model can read an error and correct its action. The loop stays simple.

**Disadvantage:** a defect in a tool can look like a model problem. Examine error results when you develop.

## 5. Shorten first, then summarize

**Decision:** haaarrr shortens long output and old results first. It asks a model for a summary only when necessary.

**Reason:** each request sends the full conversation. Short text costs less. The start and end of output usually have the important data.

**Disadvantage:** a summary can lose a fact that is necessary later.

## 6. One internal message format

**Decision:** the internal format uses typed content blocks. Each adapter converts it. All tool results for one turn are in one message.

**Reason:** the loop, tools, sessions and interfaces do not depend on a provider. One message keeps parallel tool calls correct.

**Disadvantage:** each new provider function needs conversion in two directions.

## 7. Local model first

**Decision:** a local model can do simple steps. A failed step goes to the remote model.

**Reason:** many steps are simple, and a local model has no request cost.

**Disadvantage:** two models behave differently. A failed local step adds time and cost.

## 8. Optional sandbox

**Decision:** file tools check paths. The shell needs a sandbox, which is optional.

**Reason:** a path check cannot limit a shell. An optional sandbox keeps the installation small.

**Disadvantage:** without a sandbox, a command can access all of your files. A sandbox can also stop necessary commands.

## 9. Git checkpoints and worktrees

**Decision:** haaarrr saves file copies in memory. It can also save git commits and use worktrees.

**Reason:** copies in memory are lost after a failure and do not include shell changes. Git commits stay.

**Disadvantage:** ignored files are not in a checkpoint. A restore removes newer files.

## 10. MCP and hooks

**Decision:** haaarrr has a small MCP client and command hooks.

**Reason:** you can add tools and policies without a change to the loop.

**Disadvantage:** only stdio is available. Hooks and servers are programs with your permissions.

## 11. Attachments

**Decision:** images go to the model as data. haaarrr converts documents to text on your computer.

**Reason:** the rest of the code does not depend on the provider, and text-only models can read documents.

**Disadvantage:** images make sessions large. The text extraction is not perfect.

## 12. Evaluation

**Decision:** a small evaluation runner makes isolated workspaces and JSONL logs.

**Reason:** you need measurements to compare changes.

**Disadvantage:** the tasks are small. Their results are not industry benchmark results.

## 13. Repository map without dependencies

**Decision:** haaarrr uses Python syntax trees and simple patterns to find symbols.

**Reason:** this helps the model in an unknown project, without more packages.

**Disadvantage:** it misses some symbols and does not know types or references.

## 14. Two interfaces

**Decision:** the full-screen interface uses Textual. The plain interface stays available.

**Reason:** the two interfaces use the same loop and callbacks. Scripts can use the plain or headless form.

**Disadvantage:** the full-screen interface adds a dependency and more code.

## 15. Git status in the TUI

**Decision:** the TUI reads the repository name, branch, changed-file count and line status directly from `git`.

**Reason:** the sidebar and the file viewer must show the real working tree without a new dependency. A short timeout and no optional locks keep the interface responsive.

**Disadvantage:** large repositories can make a `git status` or `git diff` call slow. The file viewer sets the line marks again only when it loads or reloads a file.
