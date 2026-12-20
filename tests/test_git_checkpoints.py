from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from haaarrr.checkpoints import CheckpointStore
from haaarrr.git_checkpoints import (
    GitCheckpointManager,
    GitError,
    create_worktree,
    find_repo_root,
    remove_worktree,
)
from tests.helpers import temp_dir


def make_repo() -> str:
    root = temp_dir("haaarrr-git-repo-")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    Path(root, "a.txt").write_text("one", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "initial"], cwd=root, check=True)
    return root


def test_find_repo_root_and_non_repo() -> None:
    root = make_repo()
    sub = Path(root, "src")
    sub.mkdir()
    assert find_repo_root(str(sub)) == str(Path(root).resolve())
    assert find_repo_root(temp_dir()) is None


def test_git_checkpoint_restores_tracked_and_untracked_files_without_moving_head() -> None:
    root = make_repo()
    head_before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout
    Path(root, "a.txt").write_text("two", encoding="utf-8")
    Path(root, "b.txt").write_text("new", encoding="utf-8")
    manager = GitCheckpointManager(root)
    checkpoint = manager.checkpoint("snapshot")
    assert checkpoint is not None
    assert checkpoint.commit

    Path(root, "a.txt").write_text("three", encoding="utf-8")
    Path(root, "b.txt").unlink()
    Path(root, "c.txt").write_text("extra", encoding="utf-8")
    message = manager.undo()
    assert message is not None and "Restored git checkpoint" in message
    assert Path(root, "a.txt").read_text(encoding="utf-8") == "two"
    assert Path(root, "b.txt").read_text(encoding="utf-8") == "new"
    assert not Path(root, "c.txt").exists()
    head_after = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout
    assert head_after == head_before
    assert manager.undo() is None


def test_git_checkpoint_manager_on_non_repo_and_checkpoint_store_integration() -> None:
    manager = GitCheckpointManager(temp_dir())
    assert manager.available is False
    assert manager.checkpoint() is None

    root = make_repo()
    store = CheckpointStore(GitCheckpointManager(root))
    path = Path(root, "a.txt")
    path.write_text("before", encoding="utf-8")
    created = store.snapshot_all("turn")
    assert created is not None
    path.write_text("after", encoding="utf-8")
    assert store.undo() == f"Restored git checkpoint {created.commit[:8]}"
    assert path.read_text(encoding="utf-8") == "before"


def test_worktree_create_and_remove() -> None:
    root = make_repo()
    Path(root, "main-only.txt").write_text("main", encoding="utf-8")
    wt = create_worktree(root, path=os.path.join(temp_dir("haaarrr-wt-parent-"), "wt"), branch="test-branch")
    assert Path(wt.path).is_dir()
    assert Path(wt.path, "a.txt").read_text(encoding="utf-8") == "one"
    assert not Path(wt.path, "main-only.txt").exists()
    branch = subprocess.run(["git", "branch", "--list", "test-branch"], cwd=root, capture_output=True, text=True, check=True)
    assert "test-branch" in branch.stdout
    remove_worktree(root, wt.path)
    assert not Path(wt.path).exists()


def test_worktree_errors_outside_repo_or_without_commits() -> None:
    with pytest.raises(GitError):
        create_worktree(temp_dir())
    empty = temp_dir("haaarrr-empty-repo-")
    subprocess.run(["git", "init", "-q"], cwd=empty, check=True)
    with pytest.raises(GitError):
        create_worktree(empty)
