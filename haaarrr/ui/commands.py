"""commands.py: slash commands for the REPL (/mode, /permissions, ...).   [YOU: 5.1d, 5.3c, 5.4d, 8.3, 11.1e]

Each command takes the argument text and the shared SessionState and returns
the message to print. They never print or exit themselves, which is what
makes them testable. The REPL calls `handle_slash` before sending a line to the model.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from haaarrr.checkpoints import CheckpointStore
from haaarrr.modes import MODES, Mode
from haaarrr.permissions import LEVELS, PermissionLevel
from haaarrr.skills import Skill


@dataclass(frozen=True)
class CommandInfo:
    usage: str
    description: str


SLASH_COMMANDS: tuple[CommandInfo, ...] = (
    CommandInfo("/help", "show commands, skills and key bindings"),
    CommandInfo("/clear", "clear conversation history"),
    CommandInfo("/compact", "compact conversation history now"),
    CommandInfo("/mode [code|chat]", "switch mode"),
    CommandInfo("/permissions [manual|auto-safe|yolo]", "set permission level"),
    CommandInfo("/undo", "undo last checkpoint / git checkpoint"),
    CommandInfo("/workflow [name|auto]", "override workflow"),
    CommandInfo("/skill [name]", "list skills or load one for your next message"),
    CommandInfo("/skills [name]", "list available skills with descriptions"),
    CommandInfo("/attach <path>", "attach image/document to next message"),
    CommandInfo("/detach", "clear pending attachments"),
    CommandInfo("/sessions", "open session picker"),
    CommandInfo("/theme [dark|light]", "switch TUI theme"),
    CommandInfo("/exit", "quit (alias /quit)"),
)


def command_help_text() -> str:
    width = max(len(info.usage) for info in SLASH_COMMANDS)
    return "\n".join(f"  {info.usage:<{width}}  {info.description}" for info in SLASH_COMMANDS)


@dataclass
class SessionState:
    mode: Mode = "code"
    level: PermissionLevel = "manual"
    # None = let the selector (stage 8) choose per task.
    workflow: str | None = None
    checkpoints: CheckpointStore = field(default_factory=CheckpointStore)
    # name -> Skill body lookups are added in stage 11; see cmd_skill.
    skills: dict[str, Skill] = field(default_factory=dict)
    # Set by /skill: the REPL prepends this skill's body to the next user message.
    pending_skill: str | None = None
    # Paths added by /attach or --attach; attached to the next user message.
    pending_attachments: list[str] = field(default_factory=list)


# TODO(5.1d): /mode [code|chat]
# HINT: No argument -> "Mode: code (available: code, chat)". Valid -> set state.mode and return "Mode set to chat".
#       Anything else -> "Unknown mode 'x'. Choose: code, chat" and leave the state alone.
def cmd_mode(arg: str, state: SessionState) -> str:
    choice = arg.strip()
    if not choice:
        return f"Mode: {state.mode} (available: {', '.join(MODES)})"
    if choice not in MODES:
        return f"Unknown mode '{choice}'. Choose: {', '.join(MODES)}"
    state.mode = choice
    return f"Mode set to {choice}"


# TODO(5.3c): /permissions [manual|auto-safe|yolo]
# HINT: Same shape as cmd_mode. Setting "yolo" should ALSO say "Warning: every tool call will run without asking."
def cmd_permissions(arg: str, state: SessionState) -> str:
    choice = arg.strip()
    if not choice:
        return f"Permissions: {state.level} (available: {', '.join(LEVELS)})"
    if choice not in LEVELS:
        return f"Unknown permissions level '{choice}'. Choose: {', '.join(LEVELS)}"
    state.level = choice
    if choice == "yolo":
        return "Permissions set to yolo. Warning: every tool call will run without asking."
    return f"Permissions set to {choice}"


# TODO(5.4d): /undo
# HINT: state.checkpoints.undo() returns a description or None. None -> "Nothing to undo."
def cmd_undo(arg: str, state: SessionState) -> str:
    description = state.checkpoints.undo()
    return description if description is not None else "Nothing to undo."


# TODO(8.3): /workflow [name|auto]
# HINT: Valid names come from haaarrr.workflows.base.WORKFLOW_NAMES. "auto" sets state.workflow = None.
#       No argument -> "Workflow: auto" or "Workflow: prompt_chain". Unknown -> "Unknown workflow 'x'. Choose: ..."
def cmd_workflow(arg: str, state: SessionState) -> str:
    from haaarrr.workflows.base import WORKFLOW_NAMES

    choice = arg.strip()
    if not choice:
        return f"Workflow: {state.workflow or 'auto'}"
    if choice == "auto":
        state.workflow = None
        return "Workflow set to auto"
    if choice not in WORKFLOW_NAMES:
        return f"Unknown workflow '{choice}'. Choose: {', '.join([*WORKFLOW_NAMES, 'auto'])}"
    state.workflow = choice
    return f"Workflow set to {choice}"


# TODO(11.1e): /skill [name]
# HINT: No argument -> list "name: description" lines for state.skills (sorted), or "No skills loaded."
#       Known name -> state.pending_skill = name; return f"Skill '{name}' will be used for your next message."
#       Unknown -> "Unknown skill 'x'."
def cmd_skill(arg: str, state: SessionState) -> str:
    name = arg.strip()
    if not name:
        if not state.skills:
            return "No skills loaded."
        return "\n".join(f"{n}: {state.skills[n].description}" for n in sorted(state.skills))
    if name not in state.skills:
        return f"Unknown skill '{name}'."
    state.pending_skill = name
    return f"Skill '{name}' will be used for your next message."


def cmd_skills(arg: str, state: SessionState) -> str:
    name = arg.strip()
    if name:
        return cmd_skill(name, state)
    if not state.skills:
        return "No skills loaded."
    width = max(len(skill_name) for skill_name in state.skills)
    lines = ["Available skills (load one with /skill <name>):"]
    for skill_name in sorted(state.skills):
        skill = state.skills[skill_name]
        lines.append(f"  {skill_name:<{width}}  {skill.description}  [{skill.mode}]")
    return "\n".join(lines)


def cmd_attach(arg: str, state: SessionState) -> str:
    path = arg.strip()
    if not path:
        if not state.pending_attachments:
            return "No pending attachments. Usage: /attach <path>"
        return "Pending attachments:\n" + "\n".join(state.pending_attachments)
    state.pending_attachments.append(path)
    return f"Attached {path} to your next message."


def cmd_detach(arg: str, state: SessionState) -> str:
    if not state.pending_attachments:
        return "No pending attachments."
    state.pending_attachments.clear()
    return "Cleared pending attachments."


COMMANDS: dict[str, Callable[[str, SessionState], str]] = {
    "mode": cmd_mode,
    "permissions": cmd_permissions,
    "undo": cmd_undo,
    "workflow": cmd_workflow,
    "skill": cmd_skill,
    "skills": cmd_skills,
    "attach": cmd_attach,
    "detach": cmd_detach,
}


def handle_slash(line: str, state: SessionState) -> str | None:
    """Run a slash command. Returns its message, or None if `line` is not a command. [GIVEN]"""
    if not line.startswith("/"):
        return None
    name, _, arg = line[1:].partition(" ")
    if name == "help":
        lines = ["Commands", command_help_text()]
        if state.skills:
            lines.extend(["", "Skills", cmd_skills("", state)])
        return "\n".join(lines)
    fn = COMMANDS.get(name)
    if fn is None:
        return None  # not ours (e.g. /exit): let the REPL handle it
    return fn(arg.strip(), state)
