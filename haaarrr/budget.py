"""budget.py: stop the session before it eats your wallet.   [YOU: 10.5]"""

from __future__ import annotations

from dataclasses import dataclass, field

from haaarrr.types import Usage


@dataclass
class Budget:
    max_cost_usd: float | None = None
    max_tokens: int | None = None
    used: Usage = field(default_factory=Usage)

    # TODO(10.5a): Add a turn's usage to the running total.
    # HINT: add input_tokens and output_tokens; cost_usd is None-able on both sides: treat None as 0.
    #       Keep self.used.cost_usd None if nothing has reported a cost yet (local models report none).
    def add(self, usage: Usage) -> None:
        self.used.input_tokens += usage.input_tokens
        self.used.output_tokens += usage.output_tokens
        if usage.cost_usd is not None:
            self.used.cost_usd = (self.used.cost_usd or 0.0) + usage.cost_usd

    # TODO(10.5b): Has a limit been hit?  Return a reason string, or None.
    # HINT: cost limit: (used.cost_usd or 0) >= max_cost_usd -> f"cost limit reached: ${spent:.4f} of ${max:.2f}"
    #       token limit: input + output >= max_tokens -> f"token limit reached: {n} of {max}"
    #       Cost is checked first. No limits set -> None.
    def exceeded(self) -> str | None:
        if self.max_cost_usd is not None:
            spent = self.used.cost_usd or 0.0
            if spent >= self.max_cost_usd:
                return f"cost limit reached: ${spent:.4f} of ${self.max_cost_usd:.2f}"
        if self.max_tokens is not None:
            total = self.used.input_tokens + self.used.output_tokens
            if total >= self.max_tokens:
                return f"token limit reached: {total} of {self.max_tokens}"
        return None

    # TODO(10.5c): A one-line status for the REPL.
    # HINT: f"{in} in / {out} out tokens" then, if cost_usd is not None, f" · ${cost:.4f}" and, if a cost
    #       limit exists, f" / ${max:.2f}". Example: "1200 in / 300 out tokens · $0.0123 / $1.00"
    def status_line(self) -> str:
        line = f"{self.used.input_tokens} in / {self.used.output_tokens} out tokens"
        if self.used.cost_usd is not None:
            line += f" · ${self.used.cost_usd:.4f}"
            if self.max_cost_usd is not None:
                line += f" / ${self.max_cost_usd:.2f}"
        return line
