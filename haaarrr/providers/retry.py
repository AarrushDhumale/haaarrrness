"""retry.py: survive rate limits and flaky networks.   [YOU: 10.3]

OpenRouter and every provider return 429 (slow down) and 5xx (our problem)
now and then. A harness that dies on the first one is unusable for a
20-minute agent run. Retry with exponential backoff and JITTER (random
spread, so many clients don't retry in lockstep).

READ: AWS Architecture Blog, "Exponential Backoff And Jitter".
"""

from __future__ import annotations

import asyncio
import random
import re
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field

from haaarrr.providers.provider import Provider, ProviderRequest, StreamEvent


# TODO(10.3a): Is this error worth retrying?
# HINT: Error strings from our adapters start with the HTTP status: "429: ...", "503: ...".
#       Retryable: starts with "429", or with "5" followed by two digits (500-599), or contains
#       "timed out", "timeout" or "connection" (case-insensitive).
#       NOT retryable: 400, 401, 402, 403, 404 (your request or key is wrong; retrying can't fix it), "aborted".
def is_retryable(error: str) -> bool:
    text = error.strip()
    if not text or text.lower() == "aborted":
        return False
    if text.startswith("429") or re.match(r"^5\d{2}", text):
        return True
    lowered = text.lower()
    return any(token in lowered for token in ("timed out", "timeout", "connection"))


# TODO(10.3b): How long to wait before retry number `attempt` (0 = first retry)?
# HINT: ceiling = min(cap, base * 2 ** attempt); return rng() * ceiling  ("full jitter").
#       rng is a function returning a float in [0, 1): random.random in production, fixed in tests.
def backoff_delay(attempt: int, rng: Callable[[], float] = random.random, base: float = 0.5, cap: float = 30.0) -> float:
    ceiling = min(cap, base * (2**attempt))
    return float(rng() * ceiling)


@dataclass
class RetryingProvider:
    inner: Provider
    max_retries: int = 3
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    rng: Callable[[], float] = random.random
    name: str = field(default="retrying")

    # TODO(10.3c): Stream from `inner`, retrying failures that happen BEFORE any output.
    # HINT: for attempt in range(self.max_retries + 1):
    #         iterate self.inner.stream(req). Remember whether you've yielded anything.
    #         On an "error" event: if nothing has been yielded yet AND is_retryable(error) AND attempts remain ->
    #            await self.sleep(backoff_delay(attempt, self.rng)); break out of the inner loop to try again.
    #         Otherwise yield the error (and stop).
    #         Any other event: yield it and mark "started".
    #         A stream that finishes normally ends the whole function.
    # GOTCHA: once text has been shown to the user you CAN'T retry without duplicating it. Only retry
    #         errors that arrive as the first event. (Mid-stream errors are surfaced, not retried.)
    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        for attempt in range(self.max_retries + 1):
            yielded = False
            retry = False
            async for event in self.inner.stream(req):
                if event.get("type") == "error":
                    error = str(event.get("error") or "")
                    if not yielded and is_retryable(error) and attempt < self.max_retries:
                        await self.sleep(backoff_delay(attempt, self.rng))
                        retry = True
                        break
                    yield event
                    return
                yielded = True
                yield event
            if retry:
                continue
            return
