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
    raise NotImplementedError("TODO(7.1): check_local_health")


# TODO(7.2a): Cheap heuristic: is this task easy or hard?
# HINT: "hard" if needs_edit, or len(text) > LONG_TASK_CHARS, or any HARD_WORDS appears in text.lower().
#       Otherwise "easy".
# HINT: Heuristics first, LLM classifier later: a regex costs nothing and is easy to debug.
def classify_task(text: str, needs_edit: bool = False) -> Difficulty:
    raise NotImplementedError("TODO(7.2a): classify_task")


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
        raise NotImplementedError("TODO(7.2b): Router.route")


# TODO(7.3a): Should a LOCAL attempt be thrown away and retried on the remote model?
# HINT: events is the full list of stream events from the local model.
#       - an "error" event -> return its text, prefixed "local error: "
#       - a message_done whose message has a tool_use block with "_parse_error" in its input
#         -> return "local model produced invalid tool JSON"
#       - otherwise None (keep the local answer).
# HINT: Weak models most often fail at tool-call JSON. That is exactly the failure to catch.
def escalation_reason(events: list[StreamEvent]) -> str | None:
    raise NotImplementedError("TODO(7.3a): escalation_reason")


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
    async def stream(self, req: ProviderRequest) -> AsyncGenerator[StreamEvent, None]:
        raise NotImplementedError("TODO(7.3b): RoutedProvider.stream")
        yield  # pragma: no cover
