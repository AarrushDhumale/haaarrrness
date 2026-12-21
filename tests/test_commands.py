from __future__ import annotations

from haaarrr.skills import Skill
from haaarrr.ui.commands import SessionState, cmd_mode, cmd_permissions, cmd_skill, cmd_skills, cmd_undo, cmd_workflow, handle_slash
from tests.helpers import temp_dir


def test_5_1d_mode() -> None:
    s = SessionState()
    assert cmd_mode("", s) == "Mode: code (available: code, chat)"
    assert cmd_mode("chat", s) == "Mode set to chat" and s.mode == "chat"
    assert cmd_mode("zzz", s) == "Unknown mode 'zzz'. Choose: code, chat" and s.mode == "chat"


def test_5_3c_permissions() -> None:
    s = SessionState()
    assert cmd_permissions("auto-safe", s) == "Permissions set to auto-safe" and s.level == "auto-safe"
    assert "Warning" in cmd_permissions("yolo", s)
    assert str(s.level) == "yolo"
    assert "Unknown" in cmd_permissions("x", s)
    assert str(s.level) == "yolo"
    assert cmd_permissions("", s).startswith("Permissions: yolo")


def test_5_4d_undo() -> None:
    import os

    s = SessionState()
    assert cmd_undo("", s) == "Nothing to undo."
    p = os.path.join(temp_dir(), "a.txt")
    s.checkpoints.snapshot(p)
    open(p, "w").write("x")
    assert cmd_undo("", s) == "Removed new file a.txt"


def test_8_3_workflow() -> None:
    s = SessionState()
    assert cmd_workflow("", s) == "Workflow: auto"
    assert cmd_workflow("prompt_chain", s) == "Workflow set to prompt_chain" and s.workflow == "prompt_chain"
    assert cmd_workflow("", s) == "Workflow: prompt_chain"
    assert cmd_workflow("auto", s) == "Workflow set to auto" and s.workflow is None
    assert cmd_workflow("nope", s).startswith("Unknown workflow 'nope'. Choose: ")


def test_11_1e_skill() -> None:
    s = SessionState(skills={"b": Skill("b", "Bee", "body"), "a": Skill("a", "Ay", "body")})
    assert cmd_skill("", s) == "a: Ay\nb: Bee"
    assert cmd_skill("a", s) == "Skill 'a' will be used for your next message." and s.pending_skill == "a"
    assert cmd_skill("zz", s) == "Unknown skill 'zz'."
    assert cmd_skill("", SessionState()) == "No skills loaded."


def test_5_5_dispatch_is_given() -> None:
    s = SessionState()
    assert handle_slash("hello", s) is None
    assert handle_slash("/exit", s) is None
    assert handle_slash("/help", s) is not None


def test_skills_command_and_help_descriptions() -> None:
    s = SessionState(skills={"b": Skill("b", "Bee description", "body"), "a": Skill("a", "Ay description", "body")})
    listing = cmd_skills("", s)
    assert "Available skills" in listing
    assert "Bee description" in listing and "Ay description" in listing
    assert cmd_skills("a", s) == "Skill 'a' will be used for your next message."
    assert s.pending_skill == "a"
    assert cmd_skills("", SessionState()) == "No skills loaded."
    help_text = handle_slash("/help", s)
    assert help_text is not None
    assert "/compact" in help_text and "/skills" in help_text and "/theme" in help_text
    assert "list available skills with descriptions" in help_text
