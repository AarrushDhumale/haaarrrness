"""base.py: shared types for workflows.   [GIVEN]

A WORKFLOW is a fixed recipe of model calls that YOU control, as opposed to
an AGENT, where the model decides each next step. Workflows are cheaper,
faster and more predictable; use an agent only when the steps can't be known
in advance (Anthropic, "Building effective agents").

  direct               one agent loop (what stages 1-4 built)
  prompt_chain         step 1 output feeds step 2 ...
  routing              classify the input, then use a specialised prompt
  parallelization      split into independent parts (sectioning) or ask N times and vote
  orchestrator_workers a planner invents subtasks at runtime, workers do them, a synthesizer merges
  evaluator_optimizer  generate, critique, revise until the critic is satisfied
"""

from __future__ import annotations

from dataclasses import dataclass, field

from haaarrr.providers.provider import Provider, ProviderRequest, complete
from haaarrr.trace import Tracer
from haaarrr.types import Usage, text_of, user_text

# name -> the steps shown in the flowchart (ui/flow.py draws these).
WORKFLOW_STEPS: dict[str, list[str]] = {
    "direct": ["agent loop"],
    "prompt_chain": ["draft", "refine", "final"],
    "routing": ["classify", "specialised answer"],
    "parallelization": ["split", "run in parallel", "combine"],
    "orchestrator_workers": ["plan subtasks", "workers", "synthesize"],
    "evaluator_optimizer": ["generate", "evaluate", "revise"],
}
WORKFLOW_NAMES = list(WORKFLOW_STEPS)


@dataclass
class WorkflowContext:
    provider: Provider
    model: str
    system: str = "You are a helpful assistant."
    max_tokens: int = 4000
    tracer: Tracer | None = None


@dataclass
class WorkflowResult:
    text: str
    steps_run: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


async def ask(ctx: WorkflowContext, prompt: str, system: str | None = None, usage: Usage | None = None) -> str:
    """One non-streaming model call, text in, text out. If `usage` is given, add this call's tokens to it. [GIVEN]"""
    ev = await complete(
        ctx.provider,
        ProviderRequest(
            model=ctx.model,
            system=system or ctx.system,
            messages=[user_text(prompt)],
            tools=[],
            max_tokens=ctx.max_tokens,
        ),
    )
    if usage is not None:
        u = ev["usage"]
        usage.input_tokens += u.input_tokens
        usage.output_tokens += u.output_tokens
        if u.cost_usd is not None:
            usage.cost_usd = (usage.cost_usd or 0) + u.cost_usd
    return text_of(ev["message"])
