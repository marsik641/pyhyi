"""Thin wrapper around the git command line (no third-party dependencies)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pyhyi.errors import ComparisonBaseError, GitError

_BASE = ("git", "-c", "core.quotepath=false", "-c", "i18n.logOutputEncoding=utf-8")


def run_git_bytes(
    args: list[str], cwd: Path, *, stdin: bytes | None = None, ok: tuple[int, ...] = (0,)
) -> bytes:
    """Run git and return stdout; exit codes outside `ok` raise GitError."""
    try:
        proc = subprocess.run(
            [*_BASE, *args], cwd=cwd, input=stdin, capture_output=True, check=False
        )
    except FileNotFoundError as exc:
        raise GitError("git executable not found on PATH") from exc
    if proc.returncode not in ok:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"`git {' '.join(args)}` failed: {detail}")
    return proc.stdout


def run_git(args: list[str], cwd: Path, *, stdin: bytes | None = None) -> str:
    """Run git and return stdout decoded as UTF-8."""
    return run_git_bytes(args, cwd, stdin=stdin).decode("utf-8", "replace")


def comparison_base(
    root: Path, ref: str, *, rule: str = "test-weakening", head: str = "HEAD"
) -> str:
    if not ref.strip() or "\0" in ref:
        raise ComparisonBaseError(f"{rule}: base must name a Git revision")
    try:
        commit = run_git(["rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"], root)
    except GitError as exc:
        raise ComparisonBaseError(f"{rule}: cannot resolve base {ref!r} to a commit") from exc
    try:
        bases = run_git(["merge-base", "--all", commit.strip(), head], root).splitlines()
    except GitError as exc:
        raise ComparisonBaseError(
            f"{rule}: no merge base for {ref!r} and HEAD; check refs and fetch history"
        ) from exc
    if len(bases) != 1:
        raise ComparisonBaseError(f"{rule}: expected a single merge base for {ref!r} and HEAD")
    return bases[0]


@dataclass(frozen=True)
class BlobChange:
    old_path: str
    new_path: str
    old_blob: str | None
    new_blob: str | None
    status: str


def blob_changes(root: Path, base: str, target: str | None = None) -> Iterator[BlobChange]:
    """Compare two trees (or a tree and the worktree), retaining regular-file blob IDs."""
    raw = run_git_bytes(
        [
            "diff",
            "--raw",
            "-z",
            "--no-abbrev",
            "-M",
            *(["--diff-filter=MR"] if target is None else []),
            "--no-ext-diff",
            "--no-textconv",
            "--ignore-submodules=all",
            base,
            *([target] if target is not None else []),
            "--",
        ],
        root,
    )
    yield from _parse_blob_changes(raw)


def hook_blob_changes(root: Path, commit: str | None = None) -> Iterator[BlobChange]:
    """Read a commit's changes or the index prepared for the current commit."""
    options = ["--raw", "-z", "--no-renames", "--no-abbrev", "--ignore-submodules=all"]
    if commit is None:
        args = ["diff", "--cached", "--no-ext-diff", "--no-textconv", *options]
    else:
        args = ["diff-tree", "--root", "--no-commit-id", "-r", *options, commit]
    yield from _parse_blob_changes(run_git_bytes([*args, "--"], root))


def _parse_blob_changes(raw: bytes) -> Iterator[BlobChange]:
    fields = iter(raw.split(b"\0"))
    for header in fields:
        if not header:
            break
        old_mode, new_mode, old_blob, new_blob, status = header[1:].split()
        old = next(fields)
        new = next(fields) if status[:1] in {b"R", b"C"} else old
        try:
            yield BlobChange(
                old.decode(),
                new.decode(),
                old_blob.decode("ascii") if old_mode.startswith(b"100") else None,
                new_blob.decode("ascii") if new_mode.startswith(b"100") else None,
                chr(status[0]),
            )
        except UnicodeDecodeError:
            continue


def changed_blob_pairs(
    root: Path, base: str, target: str | None = None
) -> Iterator[tuple[str, str, str]]:
    """Yield old path, current path and base blob ID for modified or renamed regular files."""
    for change in blob_changes(root, base, target):
        if change.status in {"M", "R"} and change.old_blob and change.new_blob:
            yield change.old_path, change.new_path, change.old_blob


def find_root(start: Path) -> Path:
    """Return the top-level directory of the work tree containing `start`."""
    try:
        out = run_git(["rev-parse", "--show-toplevel"], cwd=start)
    except GitError as exc:
        raise GitError(f"not inside a git work tree: {start}") from exc
    return Path(out.strip())


def list_files(root: Path, *, tracked_only: bool = False) -> list[str]:
    """Tracked files plus untracked files that are not ignored.

    Untracked files are included so that junk is caught before it is
    committed. Files deleted from disk but still in the index are skipped.
    """
    args = ["ls-files", "-z", "--cached"]
    if not tracked_only:
        args.extend(["--others", "--exclude-standard"])
    out = run_git(args, cwd=root)
    paths = dict.fromkeys(p for p in out.split("\0") if p)
    return sorted(p for p in paths if (root / p).is_file())


@dataclass(frozen=True)
class Commit:
    sha: str
    parents: tuple[str, ...]
    author: str
    date: datetime
    subject: str
    body: str

    @property
    def is_merge(self) -> bool:
        return len(self.parents) > 1


# %x1f separates fields, %x1e terminates records; neither occurs in normal text.
_LOG_FORMAT = "%H%x1f%P%x1f%an%x1f%aI%x1f%s%x1f%b%x1e"


def parse_date(value: str) -> datetime:
    """Parse git's strict ISO 8601 date (`%aI`).

    git writes UTC as `Z`, which `datetime.fromisoformat` accepts only since
    Python 3.11.
    """
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def has_commits(root: Path) -> bool:
    try:
        run_git(["rev-parse", "--verify", "--quiet", "HEAD"], cwd=root)
    except GitError:
        return False
    return True


def _object_parents(root: Path, sha: str) -> tuple[str, ...]:
    # At a shallow boundary, %P is empty even for a merge. The stored commit
    # still names the parents; only the objects they point to may be missing.
    headers = run_git(["cat-file", "commit", sha], root).partition("\n\n")[0]
    return tuple(line[7:] for line in headers.splitlines() if line.startswith("parent "))


def log(root: Path, *, max_count: int | None = None, revision: str = "HEAD") -> list[Commit]:
    """Commits reachable from HEAD, newest first. Empty for a fresh repository."""
    if not has_commits(root):
        return []
    args = ["log", f"--format={_LOG_FORMAT}"]
    if max_count is not None:
        args.append(f"--max-count={max_count}")
    out = run_git([*args, revision, "--"], cwd=root)
    commits = []
    for record in out.split("\x1e"):
        record = record.lstrip("\n")
        if not record:
            continue
        sha, parents, author, date, subject, body = record.split("\x1f", 5)
        commits.append(
            Commit(
                sha=sha,
                parents=tuple(parents.split()) if parents else _object_parents(root, sha),
                author=author,
                date=parse_date(date),
                subject=subject,
                body=body.strip(),
            )
        )
    return commits


_BLAME_HEADER = re.compile(r"^([0-9a-f]{40}) \d+ (\d+)(?: \d+)?$")


def blame_author_times(root: Path, path: str, revision: str | None = None) -> dict[int, int]:
    """Author time (Unix seconds) of every committed line of a file, by line number.

    Lines not committed yet are absent. Raises GitError for files git cannot
    blame, such as untracked ones.
    """
    revisions = [revision] if revision else []
    out = run_git(["blame", "--line-porcelain", *revisions, "--", path], cwd=root)
    times: dict[int, int] = {}
    sha = ""
    line_no = 0
    for row in out.splitlines():
        if row.startswith("\t"):
            continue
        header = _BLAME_HEADER.match(row)
        if header:
            sha, line_no = header[1], int(header[2])
        elif row.startswith("author-time ") and sha.strip("0"):
            times[line_no] = int(row.split(" ", 1)[1])
    return times


def is_shallow(root: Path) -> bool:
    return run_git(["rev-parse", "--is-shallow-repository"], root).strip() == "true"


def _full_history(root: Path) -> bool:
    """Whether HEAD has commits and the clone is not shallow."""
    return has_commits(root) and not is_shallow(root)


def _changed_paths(root: Path, options: list[str]) -> Iterator[tuple[str, int, str]]:
    """Commit ID, committer time and path for each path a `git log` lists, newest first."""
    raw = run_git(["log", "--format=%x00%H %ct", "--name-only", "-z", *options], root)
    records = re.split(r"(?:^|\0)\0([a-f0-9]{40,64}) ([0-9]+)\0", raw)[1:]
    for i in range(0, len(records), 3):
        sha, stamp, paths = records[i : i + 3]
        for path in paths.removeprefix("\n").split("\0"):
            if path:
                yield sha, int(stamp), path


def file_history(root: Path, revision: str = "HEAD") -> dict[str, list[tuple[str, int]]]:
    """Commit IDs and timestamps per path, with no guesses across renames or shallow boundaries."""
    if not _full_history(root):
        return {}
    history: dict[str, list[tuple[str, int]]] = {}
    for sha, stamp, path in _changed_paths(root, ["--no-renames", "--no-merges", revision, "--"]):
        history.setdefault(path, []).append((sha, stamp))
    return history


def deleted_paths(root: Path, revision: str = "HEAD") -> dict[str, tuple[str, int]]:
    """Commit ID and committer time of the latest deletion of each path deleted in history.

    A rename deletes the old path. Merge commits are not inspected. Empty for
    shallow clones and repositories without commits.
    """
    if not _full_history(root):
        return {}
    deleted: dict[str, tuple[str, int]] = {}
    for sha, stamp, path in _changed_paths(
        root, ["--diff-filter=D", "--no-renames", revision, "--"]
    ):
        if path not in deleted or deleted[path][1] < stamp:
            deleted[path] = (sha, stamp)
    return deleted


def ignored_paths(root: Path, paths: Iterable[str], *, git_dir: str | None = None) -> set[str]:
    """The given paths that `.gitignore` rules exclude, whether they exist or not.

    Pass directories with a trailing `/`: git cannot tell that a missing path
    was a directory.
    """
    items = [p for p in paths if p]
    if not items:
        return set()
    # Exit code 1 means that none of the paths is ignored.
    options = (
        [f"--git-dir={git_dir}", f"--work-tree={root}", "-c", "core.excludesFile="]
        if git_dir
        else []
    )
    out = run_git_bytes(
        [*options, "check-ignore", "--no-index", "--stdin", "-z"],
        root,
        stdin=b"".join(p.encode() + b"\0" for p in items),
        ok=(0, 1),
    )
    return {p.decode("utf-8", "replace") for p in out.split(b"\0") if p}


def renames(root: Path, revision: str = "HEAD") -> dict[str, str]:
    """Follow only chains whose paths each had a single lifetime.

    A plain deletion breaks a chain even if another document later occupies
    the destination. Counting births also rejects reuse in parallel branches.
    """
    if not _full_history(root):
        return {}
    raw = run_git(
        ["log", "--format=", "--name-status", "--diff-filter=ADR", "-M", "-z", revision, "--"], root
    )
    fields = iter(raw.split("\0"))
    created: set[str] = set()
    ambiguous: set[str] = set()
    steps: dict[str, str] = {}
    for status in fields:
        if not status:
            continue
        path = next(fields)
        if status == "D":
            ambiguous.add(path)
            continue
        if status.startswith("R"):
            target = next(fields)
            if path in steps:
                ambiguous.add(path)
            steps[path] = target
            path = target
        if path in created:
            ambiguous.add(path)
        created.add(path)

    final: dict[str, str] = {}
    for old in steps:
        current = old
        seen: set[str] = set()
        while current in steps and current not in ambiguous and current not in seen:
            seen.add(current)
            current = steps[current]
        if current not in ambiguous and current not in seen:
            final[old] = current
    return final
