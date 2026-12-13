from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from haaarrr.session.store import SessionStore
from haaarrr.types import Message, user_text
from tests.helpers import temp_dir


def reply(t: str) -> Message:
    return {"role": "assistant", "content": [{"type": "text", "text": t}]}


def test_4_1a_create_writes_meta_line_and_makes_dir() -> None:
    d = Path(temp_dir()) / "nested" / "sessions"
    store = SessionStore(d)
    meta = store.create("/proj", "m")
    assert meta.cwd == "/proj"
    assert meta.model == "m"
    assert isinstance(meta.id, str) and meta.id
    assert meta.created_at
    lines = store.path(meta.id).read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "type": "meta",
        "id": meta.id,
        "createdAt": meta.created_at,
        "cwd": "/proj",
        "model": "m",
    }


def test_4_1a_ids_are_unique() -> None:
    store = SessionStore(temp_dir())
    assert store.create("/", "m").id != store.create("/", "m").id


def test_4_1b_round_trips_messages_in_order() -> None:
    store = SessionStore(temp_dir())
    meta = store.create("/proj", "m")
    msgs = [user_text("hi"), reply("hello"), user_text("bye")]
    for m in msgs:
        store.append(meta.id, m)
    loaded = store.load(meta.id)
    assert loaded.meta == meta
    assert loaded.messages == msgs


def test_4_1b_one_json_object_per_line() -> None:
    store = SessionStore(temp_dir())
    meta = store.create("/", "m")
    store.append(meta.id, user_text("line\nbreak"))
    lines = store.path(meta.id).read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[1])["type"] == "message"


def test_4_1d_skips_corrupt_line() -> None:
    store = SessionStore(temp_dir())
    meta = store.create("/", "m")
    store.append(meta.id, user_text("ok"))
    with open(store.path(meta.id), "a", encoding="utf-8") as f:
        f.write('{"type":"message","ts":"x","message":{"ro')
    assert store.load(meta.id).messages == [user_text("ok")]


def test_4_1d_file_without_meta_is_invalid() -> None:
    d = Path(temp_dir())
    (d / "bad.jsonl").write_text(
        json.dumps({"type": "message", "ts": "x", "message": user_text("x")}) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Invalid session file"):
        SessionStore(d).load("bad")


def test_4_1c_compaction_replaces_everything_before_it() -> None:
    store = SessionStore(temp_dir())
    meta = store.create("/", "m")
    store.append(meta.id, user_text("old 1"))
    store.append(meta.id, reply("old 2"))
    compacted = [user_text("<summary>\nstuff\n</summary>")]
    store.append_compaction(meta.id, "stuff", compacted)
    store.append(meta.id, reply("new"))
    assert store.load(meta.id).messages == [*compacted, reply("new")]


async def test_4_1e_list_newest_first_and_missing_dir() -> None:
    assert SessionStore(Path(temp_dir()) / "nope").list() == []
    store = SessionStore(temp_dir())
    a = store.create("/a", "m")
    await asyncio.sleep(0.01)
    b = store.create("/b", "m")
    listed = store.list()
    assert [s.id for s in listed] == [b.id, a.id]
    assert listed[0] == b
