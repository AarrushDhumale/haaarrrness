"""skills.py: reusable instruction packs the model loads on demand.   [YOU: 11.1]

A skill is a folder with a SKILL.md:

    ---
    name: explain-code
    description: Explain code to a beginner, step by step
    mode: both
    ---
    (the instructions, in Markdown)

Only the one-line DESCRIPTIONS go into the system prompt (cheap). The full
body is loaded only when the model calls `use_skill` or the user types
`/skill name`. That is "progressive disclosure": 20 skills cost 20 lines, not 20 pages.

Search order (later wins on name clashes): built-in, ~/.haaarrr/skills, <cwd>/.haaarrr/skills.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from haaarrr.tools.tool import ToolContext, ToolError

BUILTIN_DIR = Path(__file__).parent / "skills_builtin"


@dataclass
class Skill:
    name: str
    description: str
    body: str
    mode: str = "both"  # code | chat | both


# TODO(11.1a): Parse the text of a SKILL.md.
# HINT: It must start with a line "---". Find the closing "---" line. Lines between are "key: value" pairs
#       (split on the FIRST colon, strip both sides). The rest, stripped, is the body.
# HINT: "name" and "description" are required; mode defaults to "both". Return None when the frontmatter
#       is missing/unclosed or a required key is absent (a broken skill must not crash the harness).
def parse_skill(text: str) -> Skill | None:
    raise NotImplementedError("TODO(11.1a): parse_skill")


# TODO(11.1b): Load skills from several directories.
# HINT: for each dir in dirs (in order): for each child folder (sorted) containing SKILL.md, read it,
#       parse_skill, and store skills[skill.name] = skill. A later directory REPLACES an earlier skill of
#       the same name, which is how a project overrides a built-in.
# HINT: Missing directories are skipped silently; unreadable or unparsable files are skipped.
def load_skills(dirs: list[Path]) -> dict[str, Skill]:
    raise NotImplementedError("TODO(11.1b): load_skills")


def default_skill_dirs(cwd: str) -> list[Path]:
    """[GIVEN] built-in, then user, then project."""
    return [BUILTIN_DIR, Path.home() / ".haaarrr" / "skills", Path(os.path.join(cwd, ".haaarrr", "skills"))]


# TODO(11.1c): The system-prompt section listing available skills.
# HINT: Keep skills whose mode is "both" or equals `mode`. None left -> "".
#       Otherwise: "Available skills (load one with the use_skill tool):\n" then "- name: description" lines, sorted by name.
def skills_prompt(skills: dict[str, Skill], mode: str = "code") -> str:
    raise NotImplementedError("TODO(11.1c): skills_prompt")


class UseSkillTool:
    name = "use_skill"
    description = "Load the full instructions of a named skill, then follow them for the current task."
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "Skill name from the available skills list"}},
        "required": ["name"],
    }
    read_only = True

    def __init__(self, skills: dict[str, Skill]) -> None:
        self.skills = skills

    # TODO(11.1d): Return the skill's body.
    # HINT: unknown name -> raise ToolError(f"Unknown skill: {name}. Available: {', '.join(sorted(self.skills))}").
    #       Otherwise return f"# Skill: {name}\n\n{body}".
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        raise NotImplementedError("TODO(11.1d): UseSkillTool.execute")
