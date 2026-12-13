from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from haaarrr.skills import BUILTIN_DIR, Skill, UseSkillTool, load_skills, parse_skill, skills_prompt
from haaarrr.tools.extract import ExtractTool, validate_against_schema
from haaarrr.tools.tool import ToolContext, ToolError
from tests.helpers import FakeProvider, reply, temp_dir

GOOD = "---\nname: demo\ndescription: Do: the thing\nmode: chat\n---\n# Body\nline\n"


def test_11_1a_parse() -> None:
    s = parse_skill(GOOD)
    assert s == Skill("demo", "Do: the thing", "# Body\nline", "chat")
    s2 = parse_skill("---\nname: a\ndescription: b\n---\nhi")
    assert s2 is not None and s2.mode == "both"


def test_11_1a_broken_is_none() -> None:
    assert parse_skill("no frontmatter") is None
    assert parse_skill("---\nname: a\ndescription: b\nbody never closed") is None
    assert parse_skill("---\nname: a\n---\nbody") is None


def write_skill(root: str, folder: str, text: str) -> None:
    os.makedirs(os.path.join(root, folder))
    open(os.path.join(root, folder, "SKILL.md"), "w").write(text)


def test_11_1b_load_and_override() -> None:
    a, b = temp_dir(), temp_dir()
    write_skill(a, "x", "---\nname: x\ndescription: from a\n---\nA")
    write_skill(a, "y", "---\nname: y\ndescription: why\n---\nY")
    write_skill(b, "x", "---\nname: x\ndescription: from b\n---\nB")
    write_skill(b, "bad", "garbage")
    got = load_skills([Path(a), Path(b), Path("/does/not/exist")])
    assert sorted(got) == ["x", "y"]
    assert got["x"].description == "from b"


def test_11_1_builtin_skills_are_valid() -> None:
    got = load_skills([BUILTIN_DIR])
    assert len(got) == 11
    for name in ["explain-code", "explain-command", "fix-bug", "write-tests", "code-review", "tutor"]:
        assert name in got and got[name].body and got[name].description
    assert all(len(s.body) > 100 for s in got.values())


def test_11_1c_prompt_filters_by_mode() -> None:
    skills = {
        "b": Skill("b", "Bee", "x", "both"),
        "a": Skill("a", "Ay", "x", "code"),
        "c": Skill("c", "Sea", "x", "chat"),
    }
    assert skills_prompt(skills, "code") == "Available skills (load one with the use_skill tool):\n- a: Ay\n- b: Bee"
    assert skills_prompt(skills, "chat") == "Available skills (load one with the use_skill tool):\n- b: Bee\n- c: Sea"
    assert skills_prompt({}, "code") == ""
    assert skills_prompt({"c": Skill("c", "Sea", "x", "chat")}, "code") == ""


async def test_11_1d_use_skill() -> None:
    t = UseSkillTool({"a": Skill("a", "d", "BODY")})
    assert await t.execute({"name": "a"}, ToolContext(cwd=".")) == "# Skill: a\n\nBODY"
    with pytest.raises(ToolError, match="Unknown skill: z. Available: a"):
        await t.execute({"name": "z"}, ToolContext(cwd="."))


# ── 11.3 ─────────────────────────────────────────────────────────────────────
SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["name", "age"],
    "properties": {
        "name": {"type": "string"},
        "age": {"type": "integer"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "kind": {"enum": ["a", "b"]},
    },
}


def test_11_3a_valid() -> None:
    assert validate_against_schema({"name": "x", "age": 3, "tags": ["t"], "kind": "a"}, SCHEMA) == []


def test_11_3a_errors() -> None:
    assert validate_against_schema({"name": "x"}, SCHEMA) == ["$: missing required property 'age'"]
    assert validate_against_schema({"name": 1, "age": 3}, SCHEMA) == ["$.name: expected string"]
    assert validate_against_schema({"name": "x", "age": 3, "tags": ["t", 2]}, SCHEMA) == ["$.tags[1]: expected string"]
    assert validate_against_schema({"name": "x", "age": 3, "kind": "z"}, SCHEMA) == ["$.kind: not one of ['a', 'b']"]
    assert validate_against_schema([], SCHEMA) == ["$: expected object"]


def test_11_3a_bool_is_not_integer() -> None:
    assert validate_against_schema(True, {"type": "integer"}) == ["$: expected integer"]
    assert validate_against_schema(True, {"type": "number"}) == ["$: expected number"]
    assert validate_against_schema(2.5, {"type": "number"}) == []
    assert validate_against_schema(2.5, {"type": "integer"}) == ["$: expected integer"]
    assert validate_against_schema(None, {"type": "null"}) == []


async def test_11_3b_extract_first_try() -> None:
    p = FakeProvider([reply('Sure ```{"name": "Ann", "age": 30}```')])
    out = await ExtractTool(p, "m").execute({"text": "Ann is 30", "schema": SCHEMA}, ToolContext(cwd="."))
    assert '"name": "Ann"' in out and '"age": 30' in out
    assert len(p.requests) == 1


async def test_11_3b_retry_then_fail() -> None:
    p = FakeProvider([reply('{"name": "Ann"}'), reply('{"name": "Ann", "age": 30}')])
    out = await ExtractTool(p, "m").execute({"text": "t", "schema": SCHEMA}, ToolContext(cwd="."))
    assert '"age": 30' in out
    second = p.requests[1].messages[0]["content"][0]
    assert second["type"] == "text" and "previous answer was invalid" in second["text"] and "age" in second["text"]
    p2 = FakeProvider([reply("nope"), reply("still nope")])
    with pytest.raises(ToolError, match="Could not extract valid data"):
        await ExtractTool(p2, "m").execute({"text": "t", "schema": SCHEMA}, ToolContext(cwd="."))
