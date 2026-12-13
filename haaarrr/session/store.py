"""store.py: persist conversations as JSONL so they can be resumed.   [YOU: 4.1]

One file per session: <dir>/<id>.jsonl, one JSON object per line.
Append-only JSONL is the format pi, Claude Code and Codex all use:
  - crash-safe (a half-written last line loses one entry, not the file)
  - cheap to append (no rewrite of the whole history every turn)
  - easy to grep / replay / turn into eval data later

File layout:
  {"type":"meta","id":"...","createdAt":"...","cwd":"...","model":"..."}     <- line 1
  {"type":"message","ts":"...","message":{...}}
  {"type":"compaction","ts":"...","summary":"...","messages":[...]}         <- after compaction
  {"type":"message", ...}

(The meta keys are camelCase on disk so the files match the TypeScript version of this project.)

COMPARE: pi-mono packages/coding-agent: its session format supports BRANCHING
         (each entry has a parent id), which enables "go back and try again".
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from haaarrr.types import Message


@dataclass
class SessionMeta:
    id: str
    created_at: str  # ISO-8601 timestamp, stored on disk as "createdAt"
    cwd: str
    model: str


@dataclass
class LoadedSession:
    meta: SessionMeta
    messages: list[Message]


class SessionStore:
    def __init__(self, directory: str | Path) -> None:
        self.dir = Path(directory)

    def path(self, session_id: str) -> Path:
        return self.dir / f"{session_id}.jsonl"

    # TODO(4.1a): Create a session file with its meta line; return the meta.
    # HINT: self.dir.mkdir(parents=True, exist_ok=True)
    # HINT: id: something sortable + unique, e.g. datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    #       + "-" + uuid.uuid4().hex[:8]
    # HINT: created_at: datetime.now(timezone.utc).isoformat()
    # HINT: Write the first line: {"type": "meta", "id": ..., "createdAt": ..., "cwd": ..., "model": ...}
    #       with json.dumps(entry) + "\n" (json.dumps escapes newlines inside strings: one line per entry).
    #       Open the file with encoding="utf-8" and mode "a".
    def create(self, cwd: str, model: str) -> SessionMeta:
        raise NotImplementedError("TODO(4.1a): SessionStore.create")

    # TODO(4.1b): Append one message entry:
    #   {"type": "message", "ts": <iso timestamp>, "message": message}
    # HINT: ensure_ascii=False keeps non-English text readable on disk; the file is UTF-8.
    def append(self, session_id: str, message: Message) -> None:
        raise NotImplementedError("TODO(4.1b): SessionStore.append")

    # TODO(4.1c): Record a compaction: store the new (shortened) history:
    #   {"type": "compaction", "ts": ..., "summary": summary, "messages": messages}
    def append_compaction(self, session_id: str, summary: str, messages: list[Message]) -> None:
        raise NotImplementedError("TODO(4.1c): SessionStore.append_compaction")

    # TODO(4.1d): Rebuild the session.
    # HINT: Read the file, splitlines(), skip empty lines.
    # HINT: json.loads each line inside try/except json.JSONDecodeError: skip a corrupt
    #       line (e.g. a truncated last line after a crash) instead of failing the whole load.
    # HINT: "meta" -> meta (map "createdAt" -> created_at); "message" -> messages.append;
    #       "compaction" -> messages = list(entry["messages"]) (REPLACES everything before it).
    # HINT: No meta line -> raise ValueError("Invalid session file").
    def load(self, session_id: str) -> LoadedSession:
        raise NotImplementedError("TODO(4.1d): SessionStore.load")

    # TODO(4.1e): List sessions, newest first.
    # HINT: Return [] if self.dir doesn't exist. Otherwise glob("*.jsonl"), read the
    #       FIRST line of each for the meta, sort by created_at descending.
    # TEST: pytest tests/test_session.py
    def list(self) -> list[SessionMeta]:
        raise NotImplementedError("TODO(4.1e): SessionStore.list")
