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
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    closing: int | None = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            closing = index
            break
    if closing is None:
        return None
    meta: dict[str, str] = {}
    for line in lines[1:closing]:
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    name = meta.get("name")
    description = meta.get("description")
    if not name or not description:
        return None
    body = "\n".join(lines[closing + 1 :]).strip()
    return Skill(name=name, description=description, body=body, mode=meta.get("mode") or "both")


# TODO(11.1b): Load skills from several directories.
# HINT: for each dir in dirs (in order): for each child folder (sorted) containing SKILL.md, read it,
#       parse_skill, and store skills[skill.name] = skill. A later directory REPLACES an earlier skill of
#       the same name, which is how a project overrides a built-in.
# HINT: Missing directories are skipped silently; unreadable or unparsable files are skipped.
def load_skills(dirs: list[Path]) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    for directory in dirs:
        if not directory.is_dir():
            continue
        try:
            children = sorted(directory.iterdir(), key=lambda path: path.name)
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            skill_file = child / "SKILL.md"
            if not skill_file.is_file():
                continue
            try:
                parsed = parse_skill(skill_file.read_text(encoding="utf-8"))
            except OSError:
                continue
            if parsed is not None:
                skills[parsed.name] = parsed
    return skills


def default_skill_dirs(cwd: str) -> list[Path]:
    """[GIVEN] built-in, then user, then project."""
    return [BUILTIN_DIR, Path.home() / ".haaarrr" / "skills", Path(os.path.join(cwd, ".haaarrr", "skills"))]


# TODO(11.1c): The system-prompt section listing available skills.
# HINT: Keep skills whose mode is "both" or equals `mode`. None left -> "".
#       Otherwise: "Available skills (load one with the use_skill tool):\n" then "- name: description" lines, sorted by name.
def skills_prompt(skills: dict[str, Skill], mode: str = "code") -> str:
    selected = [
        skill for skill in skills.values() if skill.mode == "both" or skill.mode == mode
    ]
    if not selected:
        return ""
    lines = ["Available skills (load one with the use_skill tool):"]
    for skill in sorted(selected, key=lambda item: item.name):
        lines.append(f"- {skill.name}: {skill.description}")
    return "\n".join(lines)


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
        name = str(input.get("name") or "")
        skill = self.skills.get(name)
        if skill is None:
            available = ", ".join(sorted(self.skills))
            raise ToolError(f"Unknown skill: {name}. Available: {available}")
        return f"# Skill: {name}\n\n{skill.body}"
