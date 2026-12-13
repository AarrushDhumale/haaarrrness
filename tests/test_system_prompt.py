from __future__ import annotations

from pathlib import Path

from haaarrr.agent.system_prompt import BASE_PROMPT, PromptEnv, build_system_prompt, load_project_instructions
from tests.helpers import temp_dir

ENV = PromptEnv(cwd="/home/me/proj", platform="linux", date="2026-12-09", tool_names=["read_file", "bash"])


def test_1_4b_base_prompt_and_env_section() -> None:
    p = build_system_prompt(ENV)
    assert p.startswith(BASE_PROMPT.strip())
    assert "<env>" in p
    assert "</env>" in p
    for s in ["/home/me/proj", "linux", "2026-12-09", "read_file", "bash"]:
        assert s in p
    assert "<project_instructions>" not in p


def test_1_4b_project_instructions_wrapped_after_env() -> None:
    env = PromptEnv(
        cwd=ENV.cwd, platform=ENV.platform, date=ENV.date, tool_names=ENV.tool_names, project_instructions="Use tabs."
    )
    p = build_system_prompt(env)
    assert "<project_instructions>" in p
    assert "Use tabs." in p
    assert p.index("<env>") < p.index("<project_instructions>")


def test_1_4b_deterministic() -> None:
    assert build_system_prompt(ENV) == build_system_prompt(ENV)


def test_4_3_finds_files_walking_up_outermost_first() -> None:
    root = Path(temp_dir())
    inner = root / "pkg" / "app"
    inner.mkdir(parents=True)
    (root / "AGENTS.md").write_text("ROOT RULES")
    (inner / "CLAUDE.md").write_text("APP RULES")
    out = load_project_instructions(str(inner), str(root))
    assert out is not None
    assert out.index("ROOT RULES") < out.index("APP RULES")
    assert str(root / "AGENTS.md") in out
    assert str(inner / "CLAUDE.md") in out


def test_4_3_does_not_go_above_stop_at() -> None:
    root = Path(temp_dir())
    inner = root / "a"
    inner.mkdir()
    (root / "AGENTS.md").write_text("OUTSIDE")
    assert load_project_instructions(str(inner), str(inner)) is None


def test_4_3_none_when_nothing_found() -> None:
    d = temp_dir()
    assert load_project_instructions(d, d) is None


def test_1_4b_custom_base_replaces_default() -> None:
    env = PromptEnv(cwd=ENV.cwd, platform=ENV.platform, date=ENV.date, tool_names=ENV.tool_names, base="You are a chat bot.")
    p = build_system_prompt(env)
    assert p.startswith("You are a chat bot.")
    assert BASE_PROMPT.strip() not in p
    assert "<env>" in p
