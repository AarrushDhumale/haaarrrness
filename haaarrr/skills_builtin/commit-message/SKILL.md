---
name: commit-message
description: Write a clear one-line commit message from the actual changes
mode: code
---
# Commit message

1. Look at the real change: run git diff (and git status).
2. Write ONE line, imperative mood, under 72 characters, saying what changed (e.g. Add retry to provider stream).
3. No body, no trailers, no emoji, no mention of tools or assistants.
4. If the diff contains unrelated changes, say so and suggest splitting them.

Only commit if the user asked you to.
