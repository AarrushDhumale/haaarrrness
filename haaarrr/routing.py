"""routing.py: send cheap work to a local model, hard work to the API model.   [YOU: 7.1, 7.2, 7.3]

Two tiers:
  local   a model on this machine (Ollama): free and private, but weaker
  remote  OpenRouter: costs money, much stronger

The router makes ONE decision per request and always gives a reason, so
the CLI can show "summarize -> local (cheap step)". The RoutedProvider
then executes the decision, and escalates to remote if local stumbles.

READ: Anthropic, "Building effective agents": the "routing" workflow.
      Ollama docs: OpenAI compatibility (ollama.com, docs/openai.md).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field, replace
from typing import Literal

import httpx

from haaarrr.providers.provider import Provider, ProviderRequest, StreamEvent
from haaarrr.trace import Tracer
from haaarrr.types import Usage

Tier = Literal["local", "remote"]
Difficulty = Literal["easy", "hard"]
StepKind = Literal["chat", "code", "summarize", "compaction", "title", "classify", "extract"]

CHEAP_STEPS: set[str] = {"summarize", "compaction", "title", "classify"}
HARD_WORDS = ("refactor", "debug", "implement", "fix", "migrate", "architecture", "multiple files", "failing", "bug")
LONG_TASK_CHARS = 400


@dataclass
class RouteDecision:
    tier: Tier
    model: str
    reason: str


# TODO(7.1): Is the local server up?
# HINT: GET f"{base_url}/models" with the given httpx.AsyncClient (create one with a short timeout if
#       None is passed, and close it again). 200 -> True.
# HINT: ANY httpx.HTTPError or OSError -> False. Never raise: "Ollama isn't running" is a normal state.
async def check_local_health(base_url: str, client: httpx.AsyncClient | None = None) -> bool:
    owned = client is None
    http = client if client is not None else httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=1.0))
    try:
        response = await http.get(f"{base_url.rstrip('/')}/models")
        return response.status_code == 200
    except (httpx.HTTPError, OSError):
        return False
    finally:
        if owned:
            await http.aclose()


# TODO(7.2a): Cheap heuristic: is this task easy or hard?
# HINT: "hard" if needs_edit, or len(text) > LONG_TASK_CHARS, or any HARD_WORDS appears in text.lower().
#       Otherwise "easy".
# HINT: Heuristics first, LLM classifier later: a regex costs nothing and is easy to debug.
def classify_task(text: str, needs_edit: bool = False) -> Difficulty:
    if needs_edit or len(text) > LONG_TASK_CHARS:
        return "hard"
    lowered = text.lower()
    if any(word in lowered for word in HARD_WORDS):
        return "hard"
    return "easy"


@dataclass
class Router:
    remote_model: str
    local_model: str | None = None
    local_available: bool = True

    # TODO(7.2b): Decide where one step runs.
    # HINT, in this order:
    #   1. no local_model, or not local_available -> remote, reason "local model unavailable"
    #   2. step in CHEAP_STEPS -> local, reason f"{step} is a cheap step"
    #   3. step in ("chat", "extract") and classify_task(text, needs_edit) == "easy" -> local,
    #      reason "easy task: local model is enough"
    #   4. otherwise -> remote, reason "hard task: needs the stronger model"
    # HINT: model = self.local_model or self.remote_model accordingly.
    def route(self, step: StepKind, text: str = "", needs_edit: bool = False) -> RouteDecision:
        if not self.local_model or not self.local_available:
            return RouteDecision("remote", self.remote_model, "local model unavailable")
        if step in CHEAP_STEPS:
            return RouteDecision("local", self.local_model, f"{step} is a cheap step")
        if step in ("chat", "extract") and classify_task(text, needs_edit) == "easy":
            return RouteDecision("local", self.local_model, "easy task: local model is enough")
        return RouteDecision("remote", self.remote_model, "hard task: needs the stronger model")


# TODO(7.3a): Should a LOCAL attempt be thrown away and retried on the remote model?
# HINT: events is the full list of stream events from the local model.
#       - an "error" event -> return its text, prefixed "local error: "
#       - a message_done whose message has a tool_use block with "_parse_error" in its input
#         -> return "local model produced invalid tool JSON"
#       - otherwise None (keep the local answer).
# HINT: Weak models most often fail at tool-call JSON. That is exactly the failure to catch.
def escalation_reason(events: list[StreamEvent]) -> str | None:
    for event in events:
        if event.get("type") == "error":
            return f"local error: {event.get('error')}"
        if event.get("type") == "message_done":
            message = event.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, list):
                    for block in content:
                        if not isinstance(block, dict) or block.get("type") != "tool_use":
                            continue
                        tool_input = block.get("input")
                        if isinstance(tool_input, dict) and "_parse_error" in tool_input:
                            return "local model produced invalid tool JSON"
    return None


@dataclass
class RoutedProvider:
    """Implements Provider. Dispatches on req.model: the router picked it, we just obey."""

    router: Router
    local: Provider
    remote: Provider
    tracer: Tracer | None = None
    usage_by_tier: dict[str, Usage] = field(default_factory=lambda: {"local": Usage(), "remote": Usage()})
    name: str = "routed"

    # TODO(7.3b): Stream from the right provider, escalating if local fails.
    # HINT: req.model == self.router.local_model (and local_model is not None) -> LOCAL attempt:
    #         collect ALL events into a list first (don't yield yet),
    #         reason = escalation_reason(events).
    #         reason is None -> record usage under "local", then yield the collected events.
    #         reason set -> trace it (self.tracer.emit("route", f"escalating to remote: {reason}") if a
    #         tracer exists), then stream the SAME request with model=self.router.remote_model from remote.
    #       Otherwise -> stream from remote directly.
    # HINT: record usage on every message_done: add input_tokens, output_tokens and cost_usd (None -> 0)
    #       into self.usage_by_tier[tier]. Use dataclasses.replace(req, model=...) to copy a request.
    # GOTCHA: buffering local output means no live typing for local replies. That's the price of being
    #         able to retract; a smarter version would stream and only buffer tool calls.
    def _record_usage(self, tier: str, event: StreamEvent) -> None:
        if event.get("type") != "message_done":
            return
        usage = event.get("usage")
        if not isinstance(usage, Usage):
            return
        bucket = self.usage_by_tier[tier]
        bucket.input_tokens += usage.input_tokens
        bucket.output_tokens += usage.output_tokens
        if usage.cache_read_tokens is not None:
            bucket.cache_read_tokens = (bucket.cache_read_tokens or 0) + usage.cache_read_tokens
        if usage.cache_write_tokens is not None:
            bucket.cache_write_tokens = (bucket.cache_write_tokens or 0) + usage.cache_write_tokens
        if usage.cost_usd is not None:
            bucket.cost_usd = (bucket.cost_usd or 0) + usage.cost_usd

    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        local_model = self.router.local_model
        if local_model is not None and req.model == local_model:
            events: list[StreamEvent] = []
            async for event in self.local.stream(req):
                events.append(event)
            reason = escalation_reason(events)
            if reason is None:
                for event in events:
                    self._record_usage("local", event)
                for event in events:
                    yield event
                return
            if self.tracer is not None:
                self.tracer.emit("route", f"escalating to remote: {reason}")
            remote_req = replace(req, model=self.router.remote_model)
            async for event in self.remote.stream(remote_req):
                self._record_usage("remote", event)
                yield event
            return

        async for event in self.remote.stream(req):
            self._record_usage("remote", event)
            yield event
