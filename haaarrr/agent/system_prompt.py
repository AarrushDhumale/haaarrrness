"""system_prompt.py: what the model is told before anything else.   [YOU: 1.4, 4.3]

Mario Zechner's pi ships a system prompt of under 1000 tokens and does
fine. Modern models need far less hand-holding than 2024-era prompts
assumed. Start small, add a rule only when you SEE a failure it fixes.

READ: mariozechner.at: "What I learned building an opinionated and minimal coding agent"
      anthropic.com/engineering/effective-context-engineering-for-ai-agents
COMPARE: the prompts in opencode (packages/opencode/src/session/prompt/*.txt),
         and codex (codex-rs/core/prompt.md)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# TODO(1.4a): Make this yours. This is a deliberately bare starting point.
# HINT: Things worth saying: what the agent is, that it works in a real repo
#       through tools, to read code before editing it, to verify work (run
#       tests/the program), and to keep final answers short.
# HINT: Things NOT worth saying: "You are a world-class expert...", walls of
#       ALL-CAPS rules, tool docs (those belong in each tool's description).
BASE_PROMPT = """You are haaarrr, a coding agent running in the user's terminal.
You help with software tasks by using the tools available to you.
"""


@dataclass
class PromptEnv:
    cwd: str
    platform: str
    # e.g. "2026-12-09". Pass it in so tests are deterministic.
    date: str
    tool_names: list[str] = field(default_factory=list)
    # Contents of AGENTS.md etc., from load_project_instructions (4.3).
    project_instructions: str | None = None
    # Replaces BASE_PROMPT when set (stage 5.1 passes the chat-mode prompt here).
    base: str | None = None


# TODO(1.4b): Assemble the system prompt.
# HINT: env.base if set, else BASE_PROMPT, then an <env> section with cwd, platform, date and the
#       tool names, then, only if present, the project instructions wrapped
#       in <project_instructions>...</project_instructions>.
# HINT: XML-ish tags are a cheap, reliable way to delimit sections for Claude.
# GOTCHA: Prompt caching is a prefix match. Anything that changes per request
#         (a timestamp with seconds, a random id) here invalidates the cache
#         for EVERYTHING after it. A date is fine; datetime.now() is not.
# TEST: pytest -k "1.4"
def build_system_prompt(env: PromptEnv) -> str:
    base = (env.base or BASE_PROMPT).strip()
    lines = [
        base,
        "",
        "<env>",
        f"cwd: {env.cwd}",
        f"platform: {env.platform}",
        f"date: {env.date}",
        f"tools: {', '.join(env.tool_names)}",
        "</env>",
    ]
    prompt = "\n".join(lines)
    if env.project_instructions:
        prompt += (
            "\n\n<project_instructions>\n"
            + env.project_instructions.strip()
            + "\n</project_instructions>"
        )
    return prompt


INSTRUCTION_FILES = ["AGENTS.md", "CLAUDE.md"]


# TODO(4.3): Find project instructions (the AGENTS.md convention, agents.md).
# HINT: Walk from `cwd` UP through parent directories until `stop_at` (default:
#       filesystem root). In each dir, check INSTRUCTION_FILES in order.
# HINT: Collect every file found; return them ordered from OUTERMOST to
#       innermost dir (more specific instructions come last and win), each
#       prefixed with a header like "# From <path>". Join with "\n\n".
# HINT: Return None if nothing was found.
# HINT: pathlib: Path(cwd).resolve(), `d.parent == d` means you hit the root,
#       (d / name).is_file(), .read_text().
# GOTCHA: stop_at is INCLUSIVE: look in stop_at itself, but never above it.
# TEST: pytest -k "4.3"
def load_project_instructions(cwd: str, stop_at: str | None = None) -> str | None:
    current = Path(cwd).resolve()
    stop = Path(stop_at).resolve() if stop_at is not None else None
    found: list[Path] = []

    while True:
        for name in INSTRUCTION_FILES:
            candidate = current / name
            if candidate.is_file():
                found.append(candidate)
        if stop is not None and current == stop:
            break
        if current.parent == current:
            break
        current = current.parent

    if not found:
        return None
    sections = []
    for path in reversed(found):
        body = path.read_text(encoding="utf-8").strip()
        sections.append(f"# From {path}\n{body}")
    return "\n\n".join(sections)
