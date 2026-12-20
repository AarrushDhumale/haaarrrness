"""git_checkpoints.py: durable git-backed checkpoints and optional worktrees.

In-memory snapshots in checkpoints.py are quick and per-file, but they vanish
when the process exits and they only see write_file/edit_file. Git checkpoints
capture the whole working tree as a dangling commit object (no branch movement,
no working-tree stash), so they are durable and inspectable with normal git
commands. Worktree mode runs the agent in a separate `git worktree` checkout so
the user's main checkout stays untouched.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone


class GitError(RuntimeError):
    """Raised when a requested git operation cannot be performed."""


@dataclass
class GitCheckpoint:
    commit: str
    parent: str | None
    label: str
    root: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class Worktree:
    root: str
    path: str
    branch: str


def _git(root: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "user.name=haaarrr", "-c", "user.email=haaarrr@localhost", "-C", root, *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def find_repo_root(cwd: str) -> str | None:
    result = _git(cwd, "rev-parse", "--show-toplevel")
    if result.returncode != 0:
        return None
    root = result.stdout.strip()
    return root or None


class GitCheckpointManager:
    """Create dangling git commits of the whole working tree and restore them."""

    def __init__(self, cwd: str) -> None:
        self.root = find_repo_root(cwd)
        self.stack: list[GitCheckpoint] = []

    @property
    def available(self) -> bool:
        return self.root is not None

    def _has_head(self) -> bool:
        assert self.root is not None
        return _git(self.root, "rev-parse", "--verify", "HEAD").returncode == 0

    def checkpoint(self, label: str = "haaarrr checkpoint") -> GitCheckpoint | None:
        if self.root is None:
            return None
        root = self.root
        has_head = self._has_head()
        parent = _git(root, "rev-parse", "HEAD").stdout.strip() if has_head else None

        fd, temp_index = tempfile.mkstemp(prefix="haaarrr-git-index-")
        os.close(fd)
        try:
            env = os.environ.copy()
            env["GIT_INDEX_FILE"] = temp_index
            if has_head:
                read = _git(root, "read-tree", "HEAD", env=env)
            else:
                read = _git(root, "read-tree", "--empty", env=env)
            if read.returncode != 0:
                raise GitError(read.stderr.strip() or "git read-tree failed")
            added = _git(root, "add", "-A", env=env)
            if added.returncode != 0:
                raise GitError(added.stderr.strip() or "git add failed")
            tree = _git(root, "write-tree", env=env)
            if tree.returncode != 0:
                raise GitError(tree.stderr.strip() or "git write-tree failed")
            tree_sha = tree.stdout.strip()
            commit_args = ["commit-tree", tree_sha]
            if parent:
                commit_args += ["-p", parent]
            commit_args += ["-m", label]
            commit = _git(root, *commit_args)
            if commit.returncode != 0:
                raise GitError(commit.stderr.strip() or "git commit-tree failed")
            checkpoint = GitCheckpoint(
                commit=commit.stdout.strip(),
                parent=parent,
                label=label,
                root=root,
            )
            self.stack.append(checkpoint)
            return checkpoint
        finally:
            try:
                os.remove(temp_index)
            except OSError:
                pass

    def restore(self, checkpoint: GitCheckpoint) -> str:
        root = checkpoint.root
        listed = _git(root, "ls-tree", "-r", "--name-only", checkpoint.commit)
        if listed.returncode != 0:
            raise GitError(listed.stderr.strip() or "git ls-tree failed")
        expected = {line for line in listed.stdout.splitlines() if line}

        # Remove files the agent created or staged after the checkpoint but that
        # were not in the checkpoint tree. Ignored files are left alone.
        current = _git(root, "ls-files", "--cached", "--others", "--exclude-standard")
        if current.returncode == 0:
            extras = sorted(set(current.stdout.splitlines()) - expected)
            for rel in extras:
                full = os.path.join(root, rel)
                try:
                    if os.path.isfile(full) or os.path.islink(full):
                        os.remove(full)
                except OSError:
                    pass

        restored = _git(root, "restore", f"--source={checkpoint.commit}", "--staged", "--worktree", "--", ".")
        if restored.returncode != 0:
            raise GitError(restored.stderr.strip() or "git restore failed")
        return f"Restored git checkpoint {checkpoint.commit[:8]}"

    def undo(self) -> str | None:
        if not self.stack:
            return None
        checkpoint = self.stack.pop()
        return self.restore(checkpoint)


def create_worktree(cwd: str, path: str | None = None, branch: str | None = None) -> Worktree:
    root = find_repo_root(cwd)
    if root is None:
        raise GitError("Current directory is not inside a git repository")
    if _git(root, "rev-parse", "--verify", "HEAD").returncode != 0:
        raise GitError("Repository has no commits yet; make an initial commit before using --worktree")
    suffix = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    branch_name = branch or f"haaarrr/worktree-{suffix}"
    target = os.path.abspath(path or os.path.join(root, ".haaarrr", "worktrees", f"worktree-{suffix}"))
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    result = _git(root, "worktree", "add", "-b", branch_name, target)
    if result.returncode != 0:
        raise GitError(result.stderr.strip() or "git worktree add failed")
    return Worktree(root=root, path=target, branch=branch_name)


def remove_worktree(root: str, path: str) -> None:
    result = _git(root, "worktree", "remove", "--force", path)
    if result.returncode != 0:
        raise GitError(result.stderr.strip() or "git worktree remove failed")
