"""git_status.py: compact git repo/branch summary and per-line working-tree marks."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

MAX_GIT_OUTPUT = 2_000_000
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class GitSummary:
    root: str | None = None
    repo: str = ""
    branch: str = ""
    detached: bool = False
    changed: int = 0

    @property
    def available(self) -> bool:
        return self.root is not None


@dataclass
class GitLineState:
    added: set[int] = field(default_factory=set)
    modified: set[int] = field(default_factory=set)
    deleted: dict[int, int] = field(default_factory=dict)

    @property
    def deleted_count(self) -> int:
        return sum(self.deleted.values())

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.modified or self.deleted)

    def marker_for(self, line_no: int) -> str | None:
        if line_no in self.added:
            return "added"
        if line_no in self.modified:
            return "modified"
        if line_no in self.deleted:
            return "deleted"
        return None

    def counts_text(self) -> str:
        return f"+{len(self.added)} ~{len(self.modified)} -{self.deleted_count}"


def _git_cwd(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.setdefault("GIT_OPTIONAL_LOCKS", "0")
    env.setdefault("LC_ALL", "C")
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return subprocess.CompletedProcess(["git"], 1, "", "")


def find_git_root(cwd: str | Path) -> Path | None:
    """Fast parent walk for a .git marker, then let git resolve the real root."""
    current = Path(cwd).resolve()
    if not current.exists():
        return None
    marker = current if current.is_dir() else current.parent
    found = False
    for candidate in (marker, *marker.parents):
        if (candidate / ".git").exists():
            found = True
            break
    if not found:
        return None
    result = _git_cwd(marker, "rev-parse", "--show-toplevel")
    if result.returncode != 0:
        return None
    root = result.stdout.strip()
    return Path(root) if root else None


def _count_status_entries(output: str) -> int:
    tokens = output.split("\0")
    count = 0
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if not token:
            index += 1
            continue
        count += 1
        if len(token) >= 2 and ("R" in token[:2] or "C" in token[:2]):
            index += 2
        else:
            index += 1
    return count


def git_summary(cwd: str | Path) -> GitSummary:
    """Repository name, branch and changed-file count for the compact sidebar panel."""
    root = find_git_root(cwd)
    if root is None:
        return GitSummary()
    branch_result = _git_cwd(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    if branch_result.returncode == 0 and branch_result.stdout.strip():
        branch = branch_result.stdout.strip()
        detached = False
    else:
        sha_result = _git_cwd(root, "rev-parse", "--short", "HEAD")
        branch = sha_result.stdout.strip() if sha_result.returncode == 0 else ""
        detached = bool(branch)
    status_result = _git_cwd(
        root,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=normal",
    )
    changed = (
        _count_status_entries(status_result.stdout)
        if status_result.returncode == 0
        else 0
    )
    return GitSummary(
        root=str(root),
        repo=root.name,
        branch=branch,
        detached=detached,
        changed=changed,
    )


def _is_tracked(root: Path, rel: str) -> bool:
    result = _git_cwd(root, "ls-files", "--error-unmatch", "--", rel)
    return result.returncode == 0


def _is_ignored(root: Path, rel: str) -> bool:
    result = _git_cwd(root, "check-ignore", "-q", "--", rel)
    return result.returncode == 0


def _mark_deletion(
    state: GitLineState, marker_line: int, count: int, line_count: int
) -> None:
    if count <= 0:
        return
    anchor = max(1, min(marker_line, max(1, line_count)))
    state.deleted[anchor] = state.deleted.get(anchor, 0) + count


def parse_line_marks(diff: str, line_count: int) -> GitLineState:
    """Turn unified=0 hunks into added/modified/deleted line marks."""
    state = GitLineState()
    for content in diff.splitlines():
        match = _HUNK_RE.match(content)
        if match is None:
            continue
        old_start = int(match.group(1))
        old_count = int(match.group(2)) if match.group(2) is not None else 1
        new_start = int(match.group(3))
        new_count = int(match.group(4)) if match.group(4) is not None else 1
        if old_count == 0 and new_count > 0:
            for line_no in range(new_start, new_start + new_count):
                state.added.add(line_no)
        elif new_count == 0 and old_count > 0:
            anchor = new_start if new_start > 0 else 1
            _mark_deletion(state, anchor, old_count, line_count)
        elif old_count > 0 and new_count > 0:
            shared = min(old_count, new_count)
            for offset in range(shared):
                state.modified.add(new_start + offset)
            if new_count > old_count:
                for line_no in range(
                    new_start + old_count, new_start + new_count
                ):
                    state.added.add(line_no)
            elif old_count > new_count:
                anchor = new_start + new_count - 1
                _mark_deletion(state, anchor, old_count - new_count, line_count)
    return state


def file_line_status(
    cwd: str | Path, rel: str, *, line_count: int
) -> GitLineState:
    """Line marks for a working-tree file compared with HEAD."""
    root = find_git_root(cwd)
    if root is None or line_count <= 0:
        return GitLineState()
    base = Path(cwd).resolve()
    if not _is_tracked(base, rel):
        if _is_ignored(base, rel):
            return GitLineState()
        return GitLineState(added=set(range(1, line_count + 1)))
    head = _git_cwd(base, "rev-parse", "--verify", "--quiet", "HEAD")
    if head.returncode != 0:
        return GitLineState(added=set(range(1, line_count + 1)))
    diff = _git_cwd(
        base,
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--unified=0",
        "--no-renames",
        "HEAD",
        "--",
        rel,
    )
    if diff.returncode != 0 or not diff.stdout:
        return GitLineState()
    if len(diff.stdout) > MAX_GIT_OUTPUT:
        return GitLineState()
    return parse_line_marks(diff.stdout, line_count)
