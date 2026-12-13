---
name: explain-command
description: Explain a shell command piece by piece and say how risky it is
mode: both
---
# Explain a shell command

1. Split the command at pipes, &&, ; and redirects.
2. For each part give: the program, what each flag means, and what it will read or change.
3. Say what the whole line does in one sentence.
4. Rate the risk: SAFE (only reads), CAREFUL (changes files in this project), DANGEROUS (deletes, overwrites, uses sudo, downloads and runs code, touches files outside the project).
5. If it is dangerous, suggest a safer way to get the same result (for example, run it with a dry-run flag, or list what would match first).

Never run the command just to explain it.
