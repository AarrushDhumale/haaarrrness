---
name: refactor-safely
description: Refactor without changing behaviour, in small verified steps
mode: code
---
# Refactor safely

1. Run the tests first. If there are none, write a few characterization tests that pin current behaviour.
2. State the goal of the refactor in one sentence (e.g. remove duplication in X).
3. Change one thing at a time; run the tests after each step.
4. Do not mix behaviour changes into a refactor.
5. If tests break, undo that step (/undo) and try a smaller one.

Finish with a summary of what moved and what is now simpler.
