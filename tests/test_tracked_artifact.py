from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from pyhyi import engine
from pyhyi.config import parse_config
from pyhyi.findings import Finding, Severity
from pyhyi.registry import load_rules
from pyhyi.rules.artifacts import TrackedArtifact, find_artifacts

if TYPE_CHECKING:
    from conftest import GitRepo


@pytest.fixture
def repo(repo: GitRepo) -> GitRepo:
    """Keep a developer's global excludes file, which often lists .DS_Store, out of the way."""
    empty = repo.root.parent / "no-excludes"
    empty.write_text("", encoding="utf-8")
    repo.git("config", "core.excludesFile", str(empty))
    return repo


def junk(*paths: str) -> list[str]:
    """Reported paths, directories with a trailing slash."""
    return [a.path + ("/" if a.is_dir else "") for a in find_artifacts(paths, set())]


def run(repo: GitRepo, **config: Any) -> list[Finding]:
    result = engine.run(
        repo.root, parse_config(config), load_rules(plugins=False), select=["tracked-artifact"]
    )
    assert result.errors == []
    return result.findings


# --- caches and OS or editor junk ------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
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
    ],
)
def test_cache_directories_are_reported_anywhere_below_the_root(name: str) -> None:
    assert junk(f"pkg/{name}/a/x", f"pkg/{name}/y") == [f"pkg/{name}/"]
    assert junk(f"{name}/x") == [f"{name}/"]
    assert junk(f"tests/{name}/x", f"examples/a/{name}/x") == [
        f"examples/a/{name}/",
        f"tests/{name}/",
    ]


@pytest.mark.parametrize(
    "name",
    [
        ".DS_Store",
        ".ds_store",
        "Thumbs.db",
        "THUMBS.DB",
        "ehthumbs.db",
        "desktop.ini",
        "Desktop.ini",
        ".coverage",
        ".coverage.12345",
        ".coverage.host.1.2",
        ".notes.md.swp",
        ".notes.md.swo",
        "X.SWP",
    ],
)
def test_junk_files_are_reported_anywhere_below_the_root(name: str) -> None:
    assert junk(f"docs/{name}", f"examples/a/{name}") == [f"docs/{name}", f"examples/a/{name}"]


@pytest.mark.parametrize("name", [".DS_Store", "Thumbs.db", ".coverage", "x.swp", "x.pyc"])
def test_root_files_are_left_to_root_clutter(name: str) -> None:
    assert junk(name) == []


@pytest.mark.parametrize(
    "path",
    [
        "coverage/index.html",
        "dist/app.js",
        "build/lib/x.py",
        "out/index.html",
        "target/debug/app",
        ".vscode/settings.json",
        ".idea/workspace.xml",
        "logs/app.log",
        "web/.env",
        "web/.env.production",
        "pkg/.coveragerc",
        "pkg/coverage.xml",
        "pkg/x.pyc",
        "pkg/x.pyo",
        "pkg/__pycache__",
        "pkg/node_modules.py",
        "pkg/Node_Modules/x.js",
        "pkg/__PYCACHE__/x.pyc",
        "pkg/x.EGG-INFO/SOURCES.txt",
    ],
)
def test_lookalikes_are_not_junk(path: str) -> None:
    assert junk(path) == []


# --- dependency installs ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("folder", "inside"),
    [
        ("node_modules", ".package-lock.json"),
        ("node_modules", ".yarn-integrity"),
        ("node_modules", ".modules.yaml"),
        ("node_modules", ".yarn-state.yml"),
        ("node_modules", ".pnpm/lib@1.0.0/node_modules/lib/index.js"),
        ("node_modules", ".bin/tool"),
        (".venv", "pyvenv.cfg"),
        ("pkg.egg-info", "SOURCES.txt"),
        (".eggs", "README.txt"),
        (".next", "build-manifest.json"),
        (".nuxt", "nuxt.d.ts"),
        (".svelte-kit", "ambient.d.ts"),
    ],
)
def test_dependency_directories_are_reported(folder: str, inside: str) -> None:
    assert junk(f"web/{folder}/{inside}", f"web/{folder}/a/index.js") == [f"web/{folder}/"]
    assert junk(f"{folder}/{inside}") == [f"{folder}/"]


@pytest.mark.parametrize(
    "paths",
    [
        ("web/node_modules/lib/index.js", "web/node_modules/lib/package.json"),
        ("web/node_modules/lib/.package-lock.json",),  # not the installer's own file
        ("web/node_modules/.bin",),  # a file, not the directory
        ("py/.venv/lib/site.py",),
        ("src/pkg.egg-info/PKG-INFO", "src/pkg.egg-info/entry_points.txt"),
    ],
)
def test_dependency_directories_need_an_installer_file(paths: tuple[str, ...]) -> None:
    assert junk(*paths) == []


@pytest.mark.parametrize(
    "tree",
    [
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
        "Tests",
        "EXAMPLES",
    ],
)
def test_dependency_samples_in_test_and_example_trees(tree: str) -> None:
    paths = (
        f"{tree}/a/node_modules/.package-lock.json",
        f"{tree}/.venv/pyvenv.cfg",
        f"pkg/{tree}/x.egg-info/SOURCES.txt",
        f"{tree}/app/.next/build-manifest.json",
        f"{tree}/.eggs/README.txt",
    )
    assert junk(*paths) == []


def test_caches_and_junk_inside_dependency_samples_are_reported() -> None:
    paths = (
        "tests/fixtures/node_modules/.package-lock.json",
        "tests/fixtures/node_modules/a/__pycache__/x.pyc",
        "tests/fixtures/node_modules/.DS_Store",
        "tests/__pycache__/test_x.cpython-312.pyc",
    )
    assert junk(*paths) == [
        "tests/__pycache__/",
        "tests/fixtures/node_modules/.DS_Store",
        "tests/fixtures/node_modules/a/__pycache__/",
    ]


def test_one_finding_per_topmost_directory() -> None:
    paths = [
        "node_modules/.package-lock.json",
        "node_modules/a/__pycache__/x.pyc",
        "node_modules/a/node_modules/.bin/tool",
        "node_modules/a/.DS_Store",
        ".tox/py312/lib/site-packages/x.egg-info/SOURCES.txt",
    ]
    found = find_artifacts(paths, set())
    assert [(a.path, a.is_dir, a.files) for a in found] == [
        (".tox", True, 1),
        ("node_modules", True, 4),
    ]


def test_tracked_when_any_file_is_in_the_index() -> None:
    paths = ["pkg/__pycache__/a.pyc", "pkg/__pycache__/b.pyc", "docs/.DS_Store"]
    found = find_artifacts(paths, {"pkg/__pycache__/b.pyc"})
    assert [(a.path, a.tracked) for a in found] == [
        ("docs/.DS_Store", False),
        ("pkg/__pycache__", True),
    ]


# --- the rule --------------------------------------------------------------------------


def test_registered_as_a_default_error_rule() -> None:
    cls = load_rules(plugins=False)["tracked-artifact"]
    assert cls is TrackedArtifact
    assert cls.default_enabled is True
    assert cls.severity is Severity.ERROR


def test_committed_directory(repo: GitRepo) -> None:
    repo.commit("chore: init", {"pkg/__pycache__/a.pyc": "", "pkg/__pycache__/b.pyc": ""})
    (finding,) = run(repo)
    assert (finding.path, finding.key, finding.line) == ("pkg/__pycache__", "pkg/__pycache__", None)
    assert finding.severity is Severity.ERROR
    assert finding.message == (
        "`pkg/__pycache__/` is a cache or dependency directory (2 files) committed to git."
    )
    assert finding.hint == (
        "Remove it with `git rm -r --cached pkg/__pycache__` and add it to .gitignore."
    )


def test_untracked_file_that_git_does_not_ignore(repo: GitRepo) -> None:
    repo.commit("chore: init", {"README.md": ""})
    repo.write("docs/.DS_Store")
    (finding,) = run(repo)
    assert (finding.path, finding.key) == ("docs/.DS_Store", "docs/.DS_Store")
    assert finding.message == "`docs/.DS_Store` is OS, editor or bytecode junk not ignored by git."
    assert finding.hint == "Add it to .gitignore."
    repo.write(".gitignore", ".DS_Store\n")
    assert run(repo) == []


def test_file_count_and_mixed_status(repo: GitRepo) -> None:
    repo.commit("chore: init", {"web/node_modules/.package-lock.json": "{}"})
    (finding,) = run(repo)
    assert finding.message.endswith("(1 file) committed to git.")
    repo.write("web/node_modules/lib/index.js")
    (finding,) = run(repo)
    assert finding.message.endswith("(2 files) committed to git.")
    assert finding.key == "web/node_modules"


def test_committed_path_that_gitignore_already_covers(repo: GitRepo) -> None:
    repo.commit("chore: init", {"pkg/__pycache__/a.pyc": "", "docs/.DS_Store": ""})
    repo.commit("chore: ignore", {".gitignore": "__pycache__/\n.DS_Store\n"})
    assert {f.path: f.hint for f in run(repo)} == {
        "docs/.DS_Store": (
            "Remove it with `git rm -r --cached docs/.DS_Store`; .gitignore already covers it."
        ),
        "pkg/__pycache__": (
            "Remove it with `git rm -r --cached pkg/__pycache__`; .gitignore already covers it."
        ),
    }


def test_root_junk_is_reported_by_root_clutter_only(repo: GitRepo) -> None:
    repo.commit("chore: init", {".DS_Store": "", "README.md": ""})
    assert run(repo) == []
    result = engine.run(repo.root, parse_config({}), load_rules(plugins=False))
    assert [(f.rule, f.path) for f in result.findings] == [("root-clutter", ".DS_Store")]


def test_exclude_and_per_path_ignores(repo: GitRepo) -> None:
    repo.commit(
        "chore: init",
        {
            "node_modules/.package-lock.json": "",
            "vendor/node_modules/.package-lock.json": "",
            "lib/__pycache__/x.pyc": "",
        },
    )
    assert [f.path for f in run(repo)] == ["lib/__pycache__", "node_modules", "vendor/node_modules"]
    assert [f.path for f in run(repo, exclude=["vendor/**"])] == ["lib/__pycache__", "node_modules"]
    ignores = {"/node_modules": ["tracked-artifact"], "lib/**": ["tracked-artifact"]}
    assert [f.path for f in run(repo, **{"per-path-ignores": ignores})] == ["vendor/node_modules"]
