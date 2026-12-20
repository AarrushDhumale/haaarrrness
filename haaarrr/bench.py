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
        self.requests += 1
        self.chars_sent += len(json.dumps(req.messages)) + len(req.system)
        async for event in self.inner.stream(req):
            if event.get("type") == "message_done":
                usage = event.get("usage")
                if usage is not None:
                    self.input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
                    self.output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
            yield event


# TODO(10.1b): Render rows as an aligned text table.
# HINT: rows = [("baseline", {"requests": 12, "chars_sent": 40_000}), ("parallel reads", {...})].
#       Header = "name" plus the keys of the first row's dict. Left-align the name, right-align numbers,
#       separate columns with two spaces, and put a line of dashes under the header.
#       Pad each column to its widest cell.
# HINT: ints print with thousands separators ("40,000", f"{v:,}"); floats with 4 decimals and separators (f"{v:,.4f}").
def format_table(rows: list[tuple[str, dict[str, float]]]) -> str:
    if not rows:
        return ""
    keys = list(rows[0][1].keys())

    def cell(value: object) -> str:
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, int):
            return f"{value:,}"
        if isinstance(value, float):
            return f"{value:,.4f}"
        return str(value)

    table: list[list[str]] = [["name", *keys]]
    for name, values in rows:
        table.append([name, *(cell(values.get(key, 0)) for key in keys)])
    widths = [max(len(row[i]) for row in table) for i in range(len(table[0]))]
    lines: list[str] = []
    header = table[0]
    lines.append("  ".join(header[i].ljust(widths[i]) if i == 0 else header[i].rjust(widths[i]) for i in range(len(header))))
    lines.append("  ".join("-" * widths[i] for i in range(len(widths))))
    for row in table[1:]:
        lines.append(
            "  ".join(row[i].ljust(widths[i]) if i == 0 else row[i].rjust(widths[i]) for i in range(len(row)))
        )
    return "\n".join(lines)
