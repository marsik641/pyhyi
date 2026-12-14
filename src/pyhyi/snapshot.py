"""Read committed files without checking them out or invoking content filters."""

from __future__ import annotations

import subprocess
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from pyhyi import git
from pyhyi.errors import GitError


class Snapshot:
    def __init__(self, root: Path, revision: str, reader: subprocess.Popen[bytes]) -> None:
        self.root = root
        self.revision = revision
        self._reader = reader
        self._blobs: dict[str, tuple[bytes, int]] = {}
        raw = git.run_git_bytes(["ls-tree", "-r", "-l", "-z", revision], root)
        for record in raw.split(b"\0"):
            if not record:
                continue
            header, name = record.split(b"\t", 1)
            mode, kind, oid, size = header.split()
            if kind == b"blob":
                try:
                    path = name.decode()
                except UnicodeDecodeError as exc:
                    raise GitError("cannot compare a non-UTF-8 Git path") from exc
                # A symlink can be a link target. Never follow it or read it as source.
                self._blobs[path] = oid, int(size) if mode.startswith(b"100") else -1
        self.files = tuple(sorted(self._blobs))

    def read(self, path: str, limit: int | None = None) -> bytes | None:
        if path not in self._blobs:
            return None
        oid, size = self._blobs[path]
        if size < 0:
            if limit is None:
                raise GitError(f"cannot use a symlink as configuration: {path}")
            return None
        if limit is not None and size > limit:
            return None
        send, receive = self._reader.stdin, self._reader.stdout
        assert send is not None and receive is not None
        send.write(oid + b"\n")
        send.flush()
        if receive.readline().split() != [oid, b"blob", str(size).encode()]:
            raise GitError(f"cannot read Git blob for {path}")
        data = receive.read(size)
        if len(data) != size or receive.read(1) != b"\n":
            raise GitError(f"incomplete Git blob for {path}")
        return data

    def ignored_paths(self, paths: Iterable[str]) -> set[str]:
        """Run Git's ignore matcher against only the revision's ignore files."""
        items = list(paths)
        if not items:
            return set()
        with TemporaryDirectory() as tmp:
            # The user's info/exclude and personal ignore file must not affect a PR.
            directory = Path(tmp).resolve() / "patterns"
            directory.mkdir()
            git_dir = directory.parent / "metadata"
            git.run_git(["init", "--quiet", "--bare", "--template=", str(git_dir)], directory)
            for name in self.files:
                path = PurePosixPath(name)
                if path.name != ".gitignore" or self._blobs[name][1] < 0:
                    continue
                target = directory / name
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or "\\" in name
                    or ":" in name
                    or not target.resolve().is_relative_to(directory)
                ):
                    raise GitError(f"invalid ignore path: {name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as file:
                    file.write(self.read(name) or b"")
            return git.ignored_paths(directory, items, git_dir=str(git_dir))


@contextmanager
def snapshots(root: Path, base: str, head: str) -> Iterator[tuple[Snapshot, Snapshot]]:
    """Share one binary Git reader across both revisions."""
    with subprocess.Popen(
        ["git", "cat-file", "--batch"],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as reader:
        yield Snapshot(root, base, reader), Snapshot(root, head, reader)
    if reader.returncode:
        raise GitError("git cat-file failed while reading snapshots")
