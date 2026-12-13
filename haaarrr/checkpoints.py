"""checkpoints.py: undo for the agent's file edits.   [YOU: 5.4]

Autonomous edits are only comfortable if they are reversible. Before
write_file / edit_file touches a file we remember what was there; `/undo`
puts it back. (Git would do this too, but not every project is a repo and
git cannot tell you "the agent's last edit".)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolContext


@dataclass
class Snapshot:
    path: str  # absolute
    # None means the file did not exist yet.
    content: bytes | None


class CheckpointStore:
    def __init__(self) -> None:
        self.stack: list[Snapshot] = []

    # TODO(5.4a): Remember a file's current state.
    # HINT: if os.path.isfile(path): read the BYTES (open(path, "rb")); else content=None.
    # HINT: push a Snapshot onto self.stack.
    def snapshot(self, path: str) -> None:
        raise NotImplementedError("TODO(5.4a): CheckpointStore.snapshot")

    # TODO(5.4b): Undo the most recent change.
    # HINT: Empty stack -> return None. Otherwise pop a Snapshot.
    # HINT: content is None -> the agent CREATED the file, so delete it (os.remove).
    #       Otherwise write the old bytes back.
    # HINT: Return a one-line description for the user, e.g. "Restored a.py" / "Removed new file a.py".
    # GOTCHA: if the file to delete is already gone, don't crash.
    def undo(self) -> str | None:
        raise NotImplementedError("TODO(5.4b): CheckpointStore.undo")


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
        raise NotImplementedError("TODO(5.4c): CheckpointedTool.execute")
