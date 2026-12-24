from __future__ import annotations

import subprocess
from pathlib import Path

from haaarrr.ui.tui.git_status import (
    file_line_status,
    git_summary,
    parse_line_marks,
)
from tests.helpers import temp_dir


def _git(path: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def _init_repo(path: Path) -> None:
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "dev@example.com")
    _git(path, "config", "user.name", "Dev")
    (path / "app.py").write_text(
        "\n".join(f"line{index}" for index in range(1, 11)) + "\n",
        encoding="utf-8",
    )
    _git(path, "add", ".")
    _git(path, "commit", "-qm", "initial")


def test_git_status_non_repository_is_safe() -> None:
    root = Path(temp_dir())
    summary = git_summary(root)
    assert summary.available is False
    assert summary.repo == "" and summary.branch == ""
    assert not file_line_status(root, "app.py", line_count=3).has_changes


def test_git_summary_branch_detached_and_changed_count() -> None:
    root = Path(temp_dir())
    _init_repo(root)
    summary = git_summary(root)
    assert summary.available is True
    assert summary.root == str(root.resolve())
    assert summary.repo == root.name
    assert summary.branch == "main" and summary.detached is False
    assert summary.changed == 0

    (root / "app.py").write_text("changed\n", encoding="utf-8")
    (root / "new.py").write_text("new\n", encoding="utf-8")
    summary = git_summary(root)
    assert summary.changed == 2

    _git(root, "checkout", "-q", "--detach", "HEAD")
    detached = git_summary(root)
    assert detached.detached is True
    assert detached.branch == _git(root, "rev-parse", "--short", "HEAD").strip()


def test_file_line_status_marks_added_modified_and_deleted() -> None:
    root = Path(temp_dir())
    _init_repo(root)
    clean = file_line_status(root, "app.py", line_count=10)
    assert clean.has_changes is False

    original = [f"line{index}" for index in range(1, 11)]
    original[1] = "line2 MOD"
    del original[3]
    original[6:7] = ["INSERT A", "INSERT B"]
    (root / "app.py").write_text("\n".join(original) + "\n", encoding="utf-8")

    marks = file_line_status(root, "app.py", line_count=len(original))
    assert marks.added == {8}
    assert marks.modified == {2, 7}
    assert marks.deleted == {3: 1}
    assert marks.deleted_count == 1
    assert marks.counts_text() == "+1 ~2 -1"
    assert marks.marker_for(2) == "modified"
    assert marks.marker_for(3) == "deleted"
    assert marks.marker_for(8) == "added"
    assert marks.marker_for(1) is None

    (root / "untracked.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
    untracked = file_line_status(root, "untracked.py", line_count=2)
    assert untracked.added == {1, 2}
    assert untracked.modified == set() and untracked.deleted == {}

    (root / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (root / "ignored.txt").write_text("secret\n", encoding="utf-8")
    ignored = file_line_status(root, "ignored.txt", line_count=1)
    assert ignored.has_changes is False


def test_parse_line_marks_handles_hunk_shapes() -> None:
    added = parse_line_marks("@@ -0,0 +1,3 @@\n+a\n+b\n+c\n", 3)
    assert added.added == {1, 2, 3} and not added.modified and not added.deleted

    deleted = parse_line_marks("@@ -1,2 +0,0 @@\n-a\n-b\n", 1)
    assert deleted.deleted == {1: 2} and deleted.deleted_count == 2

    shrunk = parse_line_marks("@@ -4,3 +4,1 @@\n-old\n-old\n+new\n", 5)
    assert shrunk.modified == {4} and shrunk.deleted == {4: 2}
    assert shrunk.deleted_count == 2

    grown = parse_line_marks("@@ -4,1 +4,3 @@\n-old\n+new1\n+new2\n", 6)
    assert grown.modified == {4} and grown.added == {5, 6}
    assert grown.deleted == {}
