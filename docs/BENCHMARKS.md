# Benchmarks

Stage 10 starts by measuring before it changes anything. The benchmark runs a set of fixed scenarios with a fake provider and counters for tokens, characters sent, tool calls and wall time, then prints a before/after table.

## Reference numbers

These are from `.venv/bin/python scripts/benchmark.py` on the current implementation, using fixed fixtures instead of a live model:

| Scenario | Before | After |
|---|---|---|
| 6 slow reads, wall time | 0.30 s | 0.05 s |
| Context chars sent over 12 iterations | 279,398 | 107,661 (−61%) |
| Remote-model steps out of 20 | 20 ($0.20) | 3 ($0.03) |

This is what the script prints in full (wall times vary slightly per run):

```
1. Parallel read-only tool calls
name                    wall_seconds
----------------------  ------------
6 reads: one by one           0.3013
6 reads: execute_calls        0.0505

2. Context re-sent every iteration
name                       requests  chars_sent
-------------------------  --------  ----------
12 iterations: resend all        12     279,398
+ dedupe_reads                   12     168,266
+ dedupe + trim_stale            12     107,661

3. Local/remote routing
name                  remote_steps  cost_usd
--------------------  ------------  --------
20 steps: all remote            20    0.2000
20 steps: routed                 3    0.0300
```

## What each scenario shows

**Parallel read-only tool calls (10.2).** The six reads each sleep briefly to stand in for a slow disk or network call. Running them sequentially takes ~0.30 s; running consecutive read-only calls in one assistant message with `asyncio.gather` takes ~0.05 s (the slowest single read), while results stay in call order. Writes and shell commands stay sequential. `run_turn` uses this batching for read-only calls while preserving callbacks and abort checks.

**Context sent over 12 iterations (10.4).** Every model call re-sends the conversation, so repeated tool output is multiplied by the number of iterations. Deduping repeated reads of an unchanged file cuts the total from 279,398 to 168,266 characters; trimming stale results on top of that brings it to 107,661 — a 61% reduction. Fewer input tokens means lower cost, faster prompts and more room before compaction is needed. `run_turn` sends trimmed/deduped copies of history while leaving persisted history intact.

**Local/remote routing (7.x, 10.1).** Of 20 steps, 17 are cheap (titles, summaries, classification, simple chat) and 3 are hard. Sending all 20 to a remote model costs $0.20 at the fixture's rates; routing the cheap ones to a local model and escalating the 3 gives $0.03, with the same result for the hard steps.

## How to reproduce

```bash
# from the project root; requires no API key or network
.venv/bin/python scripts/benchmark.py
```

`scripts/benchmark.py` drives the `bench`, `agent/parallel.py`, `agent/context.py`, `routing.py` and `budget.py` modules through fixtures. The measurement primitives live in `haaarrr/bench.py`: `CountingProvider` wraps any provider and records requests, input/output tokens and characters sent, and `format_table` renders the aligned table.

For live-model evaluation, `python -m haaarrr.evals` runs small isolated tasks and records pass/fail, tokens, cost, timing and JSONL trajectories; see [CONFIG.md](CONFIG.md#eval-harness-and-trajectories).

## Caveats

- The benchmark numbers come from fixed fixtures, not real models or real repositories. They show the *shape* of the improvement, not a promise about production workloads.
- Costs use fixture prices. With a real OpenRouter model, actual cost depends on the model, cache hits and token counts reported by the provider.
- If you change a prompt, a tool description or the compaction strategy, measure it the same way and compare against the baseline rather than arguing from intuition. Recording your own live eval run is good final write-up material.
