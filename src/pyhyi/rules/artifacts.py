"""tracked-artifact: caches, dependency installs and OS or editor junk below the root."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass

from pyhyi import git
from pyhyi.context import Context
from pyhyi.findings import Finding
from pyhyi.rules import Rule

# Tool caches: reported wherever they are, matched exactly.
CACHE_DIRS = frozenset(
    {
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".hypothesis",
        ".tox",
        ".nox",
        ".ipynb_checkpoints",
        "htmlcov",
        ".parcel-cache",
        ".turbo",
    }
)

# Dependency installs and build output, matched exactly. Tools that resolve
# packages keep hand-made samples of them in their tests, so these count only
# outside test and example trees, and some only with a file their installer writes.
DEPENDENCY_DIRS = frozenset({"node_modules", ".venv", ".eggs", ".next", ".nuxt", ".svelte-kit"})
EGG_INFO = ".egg-info"
INSTALL_MARKERS = {
    "node_modules": frozenset(
        {
            ".package-lock.json",
            ".yarn-integrity",
            ".modules.yaml",
            ".yarn-state.yml",
            ".pnpm/",
            ".bin/",
        }
    ),
    ".venv": frozenset({"pyvenv.cfg"}),
    EGG_INFO: frozenset({"SOURCES.txt"}),
}
SAMPLE_TREES = frozenset(
    {
        "test",
        "tests",
        "__tests__",
        "spec",
        "specs",
        "e2e",
        "fixture",
        "fixtures",
        "__fixtures__",
        "testdata",
        "test-data",
        "test_data",
        "example",
        "examples",
    }
)

# OS, editor and coverage files, matched case-insensitively.
JUNK_NAMES = frozenset({".ds_store", "thumbs.db", "ehthumbs.db", "desktop.ini", ".coverage"})
JUNK_PREFIXES = (".coverage.",)
JUNK_SUFFIXES = (".swp", ".swo")


@dataclass(frozen=True)
class Artifact:
    """A junk directory (reported as a whole) or a single junk file."""

    path: str
    is_dir: bool
    files: int
    tracked: bool


def is_junk_file(name: str) -> bool:
    lower = name.lower()
    return lower in JUNK_NAMES or lower.startswith(JUNK_PREFIXES) or lower.endswith(JUNK_SUFFIXES)


def _dependency_kind(segment: str) -> str | None:
    if segment in DEPENDENCY_DIRS:
        return segment
    return EGG_INFO if segment.endswith(EGG_INFO) else None


def find_artifacts(paths: Iterable[str], tracked: Collection[str]) -> list[Artifact]:
    """Junk among repository files; `tracked` holds the ones in the git index.

    Files in the repository root are left to root-clutter. A junk directory is
    reported once, at the topmost one, with the number of its files.
    """
    nested = [path.split("/") for path in paths if "/" in path]

    # Direct children of every directory named like a dependency install,
    # with a trailing "/" for subdirectories, to look for installer files.
    children: dict[str, set[str]] = defaultdict(set)
    for parts in nested:
        for i, segment in enumerate(parts[:-1]):
            if _dependency_kind(segment) is not None:
                child = parts[i + 1] + ("/" if i + 2 < len(parts) else "")
                children["/".join(parts[: i + 1])].add(child)

    verdicts: dict[str, bool] = {}

    def is_junk_dir(parts: list[str], i: int) -> bool:
        folder = "/".join(parts[: i + 1])
        if folder not in verdicts:
            segment = parts[i]
            kind = _dependency_kind(segment)
            if segment in CACHE_DIRS:
                verdict = True
            elif kind is None or any(s.lower() in SAMPLE_TREES for s in parts[:i]):
                verdict = False
            else:
                markers = INSTALL_MARKERS.get(kind)
                verdict = markers is None or not markers.isdisjoint(children[folder])
            verdicts[folder] = verdict
        return verdicts[folder]

    dirs: dict[str, list[str]] = defaultdict(list)
    files: list[str] = []
    for parts in nested:
        path = "/".join(parts)
        for i in range(len(parts) - 1):
            if is_junk_dir(parts, i):
                dirs["/".join(parts[: i + 1])].append(path)
                break
        else:
            if is_junk_file(parts[-1]):
                files.append(path)

    found = [
        Artifact(folder, True, len(members), any(p in tracked for p in members))
        for folder, members in dirs.items()
    ]
    found += [Artifact(path, False, 1, path in tracked) for path in files]
    return sorted(found, key=lambda a: a.path)


class TrackedArtifact(Rule):
    id = "tracked-artifact"
    summary = "Caches, bytecode and OS or editor junk must not be in the repository."

    def check(self, ctx: Context) -> Iterator[Finding]:
        found = find_artifacts(ctx.files, set(git.list_files(ctx.root, tracked_only=True)))
        committed = [_git_path(a) for a in found if a.tracked]
        ignored = git.ignored_paths(ctx.root, committed)
        for artifact in found:
            path = artifact.path
            if artifact.is_dir:
                count = "1 file" if artifact.files == 1 else f"{artifact.files} files"
                what = f"`{path}/` is a cache or dependency directory ({count})"
            else:
                what = f"`{path}` is OS, editor or bytecode junk"
            if not artifact.tracked:
                message, hint = f"{what} not ignored by git.", "Add it to .gitignore."
            elif _git_path(artifact) in ignored:
                message = f"{what} committed to git."
                hint = f"Remove it with `git rm -r --cached {path}`; .gitignore already covers it."
            else:
                message = f"{what} committed to git."
                hint = f"Remove it with `git rm -r --cached {path}` and add it to .gitignore."
            yield self.finding(message, path=path, key=path, hint=hint)


def _git_path(artifact: Artifact) -> str:
    # git check-ignore cannot tell a directory without the trailing slash.
    return f"{artifact.path}/" if artifact.is_dir else artifact.path
