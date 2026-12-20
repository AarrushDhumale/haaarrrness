"""checkpoints.py: undo for the agent's file edits.   [YOU: 5.4]

Autonomous edits are only comfortable if they are reversible. Before
write_file / edit_file touches a file we remember what was there; `/undo`
puts it back. (Git would do this too, but not every project is a repo and
git cannot tell you "the agent's last edit".)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, cast

from haaarrr.git_checkpoints import GitCheckpoint, GitCheckpointManager
from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolContext


@dataclass
class Snapshot:
    path: str  # absolute
    # None means the file did not exist yet.
    content: bytes | None


class CheckpointStore:
    def __init__(self, git: GitCheckpointManager | None = None) -> None:
        self.stack: list[Snapshot] = []
        self.git = git

    def snapshot_all(self, label: str = "haaarrr checkpoint") -> GitCheckpoint | None:
        """Create a durable whole-tree git checkpoint if git backing is enabled."""
        if self.git is None:
            return None
        return self.git.checkpoint(label)

    # TODO(5.4a): Remember a file's current state.
    # HINT: if os.path.isfile(path): read the BYTES (open(path, "rb")); else content=None.
    # HINT: push a Snapshot onto self.stack.
    def snapshot(self, path: str) -> None:
        if os.path.isfile(path):
            with open(path, "rb") as f:
                content: bytes | None = f.read()
        else:
            content = None
        self.stack.append(Snapshot(path=path, content=content))

    # TODO(5.4b): Undo the most recent change.
    # HINT: Empty stack -> return None. Otherwise pop a Snapshot.
    # HINT: content is None -> the agent CREATED the file, so delete it (os.remove).
    #       Otherwise write the old bytes back.
    # HINT: Return a one-line description for the user, e.g. "Restored a.py" / "Removed new file a.py".
    # GOTCHA: if the file to delete is already gone, don't crash.
    def undo(self) -> str | None:
        if not self.stack:
            if self.git is not None:
                return self.git.undo()
            return None
        snap = self.stack.pop()
        name = os.path.basename(snap.path)
        if snap.content is None:
            if os.path.exists(snap.path):
                os.remove(snap.path)
            return f"Removed new file {name}"
        with open(snap.path, "wb") as f:
            f.write(snap.content)
        return f"Restored {name}"


class CheckpointedTool:
    """Wraps write_file / edit_file so every call snapshots its target first. [GIVEN shell]"""

    def __init__(self, inner: Any, store: CheckpointStore) -> None:
        self.inner = inner
        self.store = store
        self.name: str = inner.name
        self.description: str = inner.description
        self.input_schema: dict[str, Any] = inner.input_schema
        self.read_only: bool = inner.read_only

    # TODO(5.4c): Snapshot, then delegate.
    # HINT: path = resolve_in_cwd(ctx.cwd, input["path"]) (it raises ToolError if outside the project,
    #       which is what we want: let it propagate). self.store.snapshot(path), then
    #       return await self.inner.execute(input, ctx).
    # GOTCHA: if input has no "path" (the loop validates required fields before calling, but be safe),
    #       just delegate without snapshotting.
    # GOTCHA: if the inner tool then FAILS (raises), the snapshot is useless: pop it back off self.store.stack.
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        raw_path = input.get("path")
        if not raw_path:
            return cast(str, await self.inner.execute(input, ctx))
        path = resolve_in_cwd(ctx.cwd, str(raw_path))
        self.store.snapshot(path)
        try:
            return cast(str, await self.inner.execute(input, ctx))
        except Exception:
            if self.store.stack and self.store.stack[-1].path == path:
                self.store.stack.pop()
            raise
