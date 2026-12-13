---
name: code-review
description: Review code changes for bugs, risks and clarity
mode: both
---
# Code review

1. Read the changed files fully, not just the diff lines.
2. Look for, in order: correctness bugs, missing error handling, security problems, missing tests, unclear naming.
3. For each finding give: file and line, what is wrong, why it matters, a concrete fix.
4. Separate MUST FIX from NICE TO HAVE.
5. Say what is good too, briefly.

Do not edit files unless asked. If nothing is wrong, say that plainly.
