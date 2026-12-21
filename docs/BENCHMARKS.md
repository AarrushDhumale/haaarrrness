# Benchmarks

`scripts/benchmark.py` measures three efficiency functions. It uses a fake provider and fixed data. It does not need a network or an API key.

```bash
.venv/bin/python scripts/benchmark.py
```

## Results

| Test | Before | After |
|---|---|---|
| Time for 6 slow file reads | 0.30 s | 0.05 s |
| Characters sent in 12 iterations | 279,398 | 107,661 (61% less) |
| Remote model steps out of 20 | 20 ($0.20) | 3 ($0.03) |

Times can change a small quantity between runs.

## What each test shows

- **Parallel reads:** read-only calls run at the same time. Results stay in call order. Write and shell calls run one at a time.
- **Smaller requests:** removal of repeated reads gives 168,266 characters. Shorter old results give 107,661 characters.
- **Routing:** 17 of the 20 steps are simple. A local model does them, and the remote model does the other 3.

## Limits

- The data and prices are fixed examples. They are not results from real models or projects.
- Real cost depends on the model, the cache and the number of tokens.

Before you change a prompt, a tool description or compaction, measure the old behavior. Then compare.

For tests with a real model, refer to [CONFIG.md](CONFIG.md#evaluation-and-logs).
