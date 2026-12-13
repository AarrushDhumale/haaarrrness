"""bench.py: measure before you optimise.   [YOU: 10.1]

Without numbers "efficiency" is a feeling. Wrap any Provider in
CountingProvider, run the same scripted tasks before and after a change, and
compare the table. These numbers (requests, tokens, tool results re-sent)
are what you put on a resume.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

from haaarrr.providers.provider import Provider, ProviderRequest, StreamEvent


@dataclass
class CountingProvider:
    inner: Provider
    requests: int = 0
    # Characters of conversation sent, summed over all requests: a proxy for input tokens re-sent.
    chars_sent: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    name: str = field(default="counting")

    # TODO(10.1a): Pass every request through and count it.
    # HINT: requests += 1. chars_sent += len(json.dumps(req.messages)) (+ len(req.system)).
    # HINT: Yield each event unchanged; on message_done add usage.input_tokens / output_tokens.
    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        raise NotImplementedError("TODO(10.1a): CountingProvider.stream")
        yield  # pragma: no cover


# TODO(10.1b): Render rows as an aligned text table.
# HINT: rows = [("baseline", {"requests": 12, "chars_sent": 40_000}), ("parallel reads", {...})].
#       Header = "name" plus the keys of the first row's dict. Left-align the name, right-align numbers,
#       separate columns with two spaces, and put a line of dashes under the header.
#       Pad each column to its widest cell.
# HINT: ints print with thousands separators ("40,000", f"{v:,}"); floats with 4 decimals and separators (f"{v:,.4f}").
def format_table(rows: list[tuple[str, dict[str, float]]]) -> str:
    raise NotImplementedError("TODO(10.1b): format_table")
