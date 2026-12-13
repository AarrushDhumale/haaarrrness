---
name: fix-bug
description: Fix a bug methodically: reproduce, hypothesize, fix, verify
mode: code
---
# Fix a bug

1. Restate the symptom in one line: expected vs actual.
2. Reproduce it. Run the failing test or command and read the real error. If you cannot reproduce it, say so and ask.
3. Form 1-3 hypotheses ranked by likelihood. Read the relevant code to test each one; do not guess.
4. Make the smallest change that fixes the root cause, not just the symptom.
5. Re-run the reproduction, then the wider test suite.
6. Report: cause, fix, how you verified it, anything still risky.

Do not refactor unrelated code during a bug fix.
