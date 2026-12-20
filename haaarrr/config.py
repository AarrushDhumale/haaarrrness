"""config.py: settings from env vars + defaults.               [GIVEN, complete]

`load_dotenv()` reads a `.env` file in the current directory into os.environ
(without overriding variables that are already set).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from haaarrr.providers.openrouter import OPENROUTER_BASE_URL


@dataclass
class AnthropicConfig:
    api_key: str | None = None
    auth_token: str | None = None
    base_url: str = "https://api.anthropic.com"


@dataclass
class LocalConfig:
    """A local OpenAI-compatible server (Ollama by default). Used by stage 7 routing."""

    base_url: str = "http://localhost:11434/v1"
    model: str | None = None


@dataclass
class Config:
    # OpenRouter API key (openrouter.ai/keys). Sent as `Authorization: Bearer ...`.
    api_key: str | None
    # OpenRouter by default; any OpenAI-compatible server works (e.g. Ollama's http://localhost:11434/v1).
    base_url: str
    # OpenRouter model slug, "vendor/model", e.g. "anthropic/claude-sonnet-5.5".
    model: str
    # Reasoning effort (3.2). None = don't ask for reasoning.
    effort: str | None
    # Output cap per request. Keep it modest on OpenRouter: it checks you can
    # afford max_tokens up front, so a huge value can 402 on a small balance.
    max_tokens: int
    # Used by compaction to decide when history is "too big".
    context_window: int
    # Where JSONL sessions are stored.
    session_dir: str
    # Shown on openrouter.ai's activity page / app rankings.
    app_name: str | None
    app_url: str | None
    # Stage 3.3 (optional): the native Anthropic Messages adapter.
    anthropic: AnthropicConfig = field(default_factory=AnthropicConfig)
    local: LocalConfig = field(default_factory=LocalConfig)
    max_cost_usd: float | None = None
    # Compaction budgets.
    reserve_tokens: int = 16_384
    keep_recent_tokens: int = 20_000
    # Optional shell sandbox: none | auto | bwrap | docker | podman.
    sandbox: str = "none"
    sandbox_image: str = "bash:5"
    sandbox_network: bool = False
    # Optional config files for permissions/hooks/MCP.
    permissions_file: str | None = None
    approvals_file: str | None = None
    hooks_file: str | None = None
    mcp_config: str | None = None
    # Durable whole-tree git checkpoints before each turn.
    git_checkpoints: bool = False


def _env_flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


def load_dotenv(path: str | Path = ".env") -> None:
    p = Path(path)
    if not p.is_file():
        return
    for raw in p.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def load_config(env: dict[str, str] | None = None) -> Config:
    e = dict(os.environ) if env is None else env
    return Config(
        api_key=e.get("OPENROUTER_API_KEY") or None,
        base_url=e.get("OPENROUTER_BASE_URL") or OPENROUTER_BASE_URL,
        model=e.get("HAAARRR_MODEL") or "anthropic/claude-sonnet-5.5",
        effort=e.get("HAAARRR_EFFORT") or None,
        max_tokens=int(e.get("HAAARRR_MAX_TOKENS") or 16000),
        context_window=int(e.get("HAAARRR_CONTEXT_WINDOW") or 200_000),
        session_dir=e.get("HAAARRR_SESSION_DIR") or str(Path.home() / ".haaarrr" / "sessions"),
        app_name=e.get("HAAARRR_APP_NAME", "haaarrr"),
        app_url=e.get("HAAARRR_APP_URL") or None,
        local=LocalConfig(
            base_url=e.get("HAAARRR_LOCAL_BASE_URL") or "http://localhost:11434/v1",
            model=e.get("HAAARRR_LOCAL_MODEL") or None,
        ),
        max_cost_usd=float(e["HAAARRR_MAX_COST"]) if e.get("HAAARRR_MAX_COST") else None,
        reserve_tokens=int(e.get("HAAARRR_RESERVE_TOKENS") or 16384),
        keep_recent_tokens=int(e.get("HAAARRR_KEEP_RECENT_TOKENS") or 20000),
        sandbox=e.get("HAAARRR_SANDBOX") or "none",
        sandbox_image=e.get("HAAARRR_SANDBOX_IMAGE") or "bash:5",
        sandbox_network=_env_flag(e.get("HAAARRR_SANDBOX_NETWORK")),
        permissions_file=e.get("HAAARRR_PERMISSIONS_FILE") or None,
        approvals_file=e.get("HAAARRR_APPROVALS_FILE") or None,
        hooks_file=e.get("HAAARRR_HOOKS_FILE") or None,
        mcp_config=e.get("HAAARRR_MCP_CONFIG") or None,
        git_checkpoints=_env_flag(e.get("HAAARRR_GIT_CHECKPOINTS")),
        anthropic=AnthropicConfig(
            api_key=e.get("ANTHROPIC_API_KEY") or None,
            auth_token=e.get("ANTHROPIC_AUTH_TOKEN") or None,
            base_url=e.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com",
        ),
    )
