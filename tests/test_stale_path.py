from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from pyhyi import engine
from pyhyi.cli import main
from pyhyi.config import parse_config
from pyhyi.errors import ConfigError
from pyhyi.findings import Finding, Severity
from pyhyi.registry import load_rules
from pyhyi.rules.stale_path import StalePath, candidate, code_spans

if TYPE_CHECKING:
    from conftest import GitRepo

UPDATE = (
    "Update or remove the mention. If the document is a historical record, "
    "add it to the historical option."
)


@pytest.fixture
def day(monkeypatch: pytest.MonkeyPatch):
    """Date the next commits on 2020-01-<n>, author and committer alike."""

    def set_day(n: int) -> None:
        stamp = datetime(2020, 1, n, tzinfo=timezone.utc).isoformat()
        monkeypatch.setenv("GIT_AUTHOR_DATE", stamp)
        monkeypatch.setenv("GIT_COMMITTER_DATE", stamp)

    return set_day


def stale(root: Path, **options: Any) -> list[Finding]:
    config = parse_config({"rules": {"stale-path": options}} if options else {})
    result = engine.run(root, config, load_rules(plugins=False), select=["stale-path"])
    assert result.errors == []
    return result.findings


def pairs(root: Path, **options: Any) -> set[tuple[str | None, str | None]]:
    return {(f.path, f.key) for f in stale(root, **options)}


def delete(repo: GitRepo, *paths: str) -> str:
    for path in paths:
        (repo.root / path).unlink()
    return repo.commit("chore: delete")


# --- spans and candidates ------------------------------------------------------------


def test_code_spans_report_the_line_of_each_span() -> None:
    text = (
        "# Title `h.md`\n"
        "\n"
        "line one `a/b.py` and\n"
        "second `c/d.py` and `c/d.py`\n"
        "\n"
        "- item `x.py`\n"
        "  more `y.py`\n"
        "\n"
        "> quote `q.md`\n"
        "> more `` r.md ``\n"
        "\n"
        "split `a\n"
        "b` then `z.py`\n"
        "\n"
        "```\n"
        "`fenced.py`\n"
        "```\n"
        "\n"
        "    `indented.py`\n"
        "\n"
        "[`label.py`](target.py)\n"
    )
    assert list(code_spans(text)) == [
        (1, "h.md"),
        (3, "a/b.py"),
        (4, "c/d.py"),
        (4, "c/d.py"),
        (6, "x.py"),
        (7, "y.py"),
        (9, "q.md"),
        (10, "r.md"),
        (12, "a b"),
        (13, "z.py"),
        (21, "label.py"),
    ]


@pytest.mark.parametrize(
    ("span", "path"),
    [
        ("scripts/x.sh", "scripts/x.sh"),
        (" docs/a.md ", "docs/a.md"),
        ("deploy/x.sh:12", "deploy/x.sh"),
        ("deploy/x.sh:12,15", "deploy/x.sh"),
        ("deploy/x.sh:10-11", "deploy/x.sh"),
        ("deploy/x.sh:117" + chr(0x2013) + "118", "deploy/x.sh"),
        ("x.sh:12", "x.sh"),
        ("old_dir/", "old_dir"),
        ("README.md", "README.md"),
        ("../up.md", "../up.md"),
        ("plain", None),
        ("https://example.com/a.md", None),
        ("mailto:a@b.c", None),
        ("C:/tools/x.exe", None),
        ("x.py:main", None),
        ("pyhyi check .", None),
        ("*.py", None),
        ("src/[id].ts", None),
        ("$HOME/x.sh", None),
        ("~/x.sh", None),
        ("<name>/x.sh", None),
        ("/", None),
    ],
)
def test_candidate(span: str, path: str | None) -> None:
    assert candidate(span) == path


# --- rule ------------------------------------------------------------------------------


def test_rule_is_opt_in_advice(capsys: pytest.CaptureFixture[str]) -> None:
    assert StalePath.default_enabled is False
    assert StalePath.severity is Severity.ADVICE
    assert main(["rules"]) == 0
    line = next(r for r in capsys.readouterr().out.splitlines() if r.startswith("stale-path"))
    assert line.endswith("(off by default)")


def test_mention_written_before_deletion(repo: GitRepo, day) -> None:
    day(1)
    repo.commit("docs: deploy", {"scripts/x.sh": "echo\n", "README.md": "Run `scripts/x.sh`.\n"})
    day(2)
    sha = delete(repo, "scripts/x.sh")
    (finding,) = stale(repo.root)
    assert (finding.path, finding.line, finding.key) == ("README.md", 1, "scripts/x.sh")
    assert finding.message == (
        f"`scripts/x.sh` was deleted in {sha[:7]} after this mention was written."
    )
    assert finding.hint == UPDATE
    assert finding.severity is Severity.ADVICE


def test_mention_written_after_or_with_the_deletion(repo: GitRepo, day) -> None:
    day(1)
    repo.commit("chore: add", {"a.sh": "a\n", "b.sh": "b\n"})
    day(2)
    (repo.root / "a.sh").unlink()
    repo.commit("chore: drop a.sh", {"NOTES.md": "`a.sh` was removed.\n"})
    day(3)
    delete(repo, "b.sh")
    day(4)
    repo.commit("docs: history", {"docs/README.md": "We dropped `b.sh`.\n"})
    assert stale(repo.root) == []


def test_later_mention_in_the_same_document_drops_the_pair(repo: GitRepo, day) -> None:
    day(1)
    repo.commit("docs: plan", {"tool.py": "x\n", "PLAN.md": "Remove `tool.py`.\n"})
    day(2)
    delete(repo, "tool.py")
    assert pairs(repo.root) == {("PLAN.md", "tool.py")}
    day(3)
    repo.commit("docs: done", {"PLAN.md": "Remove `tool.py`.\n\nDone: `tool.py` is gone.\n"})
    assert stale(repo.root) == []
    # An uncommitted line is written now, after the deletion, too.
    day(4)
    repo.commit("docs: reset", {"PLAN.md": "Remove `tool.py`.\n"})
    assert pairs(repo.root) == {("PLAN.md", "tool.py")}
    repo.write("PLAN.md", "Remove `tool.py`.\n\nNow `tool.py` is gone.\n")
    assert stale(repo.root) == []


def test_renamed_file_hint_follows_the_mention(repo: GitRepo, day) -> None:
    day(1)
    repo.commit(
        "docs: notes",
        {
            "notes/old.md": "# Old notes\n",
            "docs/a.md": "See `../notes/old.md`.\n",
            "docs/b.md": "See `notes/old.md`.\n",
        },
    )
    day(2)
    (repo.root / "kept").mkdir()
    repo.git("mv", "notes/old.md", "kept/old.md")
    repo.commit("docs: move notes")
    hints = {f.path: f.hint for f in stale(repo.root)}
    assert hints == {
        "docs/a.md": "Git history shows it was renamed: mention `../kept/old.md` instead.",
        "docs/b.md": "Git history shows it was renamed: mention `kept/old.md` instead.",
    }


def test_deleted_directory(repo: GitRepo, day) -> None:
    day(1)
    repo.commit(
        "chore: add",
        {"old_dir/a.py": "a\n", "old_dir/b.py": "b\n", "README.md": "See `old_dir/`.\n"},
    )
    day(2)
    delete(repo, "old_dir/a.py")
    assert stale(repo.root) == []
    day(3)
    sha = delete(repo, "old_dir/b.py")
    (finding,) = stale(repo.root)
    assert finding.key == "old_dir"
    assert sha[:7] in finding.message


def test_existing_and_restored_paths(repo: GitRepo, day) -> None:
    day(1)
    repo.commit(
        "chore: add",
        {"a.py": "a\n", "lib/b.py": "b\n", "README.md": "Use `a.py` and `lib/b.py`.\n"},
    )
    day(2)
    delete(repo, "lib/b.py")
    assert pairs(repo.root) == {("README.md", "lib/b.py")}
    day(3)
    repo.commit("chore: restore", {"lib/b.py": "b\n"})
    assert stale(repo.root) == []


def test_historical_documents(repo: GitRepo, day) -> None:
    documents = [
        "docs/specs/plan.md",
        "CHANGELOG.md",
        "docs/changelog.md",
        "reports/x.md",
        "docs/FOO_SUMMARY.md",
        "notes-2025-08-10.md",
    ]
    day(1)
    repo.commit("docs: add", {"tool.py": "x\n", **{d: "Uses `/tool.py`.\n" for d in documents}})
    day(2)
    delete(repo, "tool.py")
    assert stale(repo.root) == []
    assert {f.path for f in stale(repo.root, historical=[])} == set(documents)
    assert {f.path for f in stale(repo.root, historical=["reports"])} == set(documents) - {
        "reports/x.md"
    }


def test_historical_option_must_list_strings(repo: GitRepo) -> None:
    repo.commit("chore: init", {"a.txt": "a\n"})
    with pytest.raises(ConfigError, match="historical"):
        stale(repo.root, historical="specs")
    with pytest.raises(ConfigError, match="historical must be a list of strings"):
        stale(repo.root, historical=["specs", 1])


def test_code_blocks_and_link_targets_are_not_mentions(repo: GitRepo, day) -> None:
    doc = (
        "```sh\nscripts/x.sh\n`scripts/x.sh`\n```\n\n"
        "    `scripts/x.sh`\n\n"
        "[deploy](scripts/x.sh) and <scripts/x.sh>\n\n"
        "Only this one: `scripts/x.sh`.\n"
    )
    day(1)
    repo.commit("docs: add", {"scripts/x.sh": "echo\n", "README.md": doc})
    day(2)
    delete(repo, "scripts/x.sh")
    (finding,) = stale(repo.root)
    assert finding.line == 10
    assert "mentions" not in finding.message


def test_line_references(repo: GitRepo, day) -> None:
    dash = chr(0x2013)
    doc = (
        "Lines `deploy/x.sh:12`, `deploy/x.sh:12,15`,\n"
        f"`deploy/x.sh:10-14` and `deploy/x.sh:117{dash}118`.\n"
    )
    day(1)
    repo.commit("docs: add", {"deploy/x.sh": "echo\n", "deploy/y.sh": "", "README.md": doc})
    day(2)
    delete(repo, "deploy/x.sh")
    (finding,) = stale(repo.root)
    assert (finding.key, finding.line) == ("deploy/x.sh", 1)
    assert "(4 mentions)." in finding.message


def test_resolution_against_document_and_root(repo: GitRepo, day) -> None:
    day(1)
    repo.commit(
        "chore: add",
        {
            "scripts/x.sh": "x\n",
            "scripts/y.sh": "y\n",
            "lib/z.py": "z\n",
            "docs/lib/z.py": "z\n",
            "docs/a.md": "Run `../scripts/x.sh`, `scripts/y.sh` or `/scripts/y.sh`.\n",
            "docs/b.md": "Both mean something: `lib/z.py`. Outside: `../../x.sh`.\n",
        },
    )
    day(2)
    delete(repo, "scripts/x.sh", "scripts/y.sh", "lib/z.py", "docs/lib/z.py")
    assert pairs(repo.root) == {("docs/a.md", "scripts/x.sh"), ("docs/a.md", "scripts/y.sh")}


def test_bare_names_resolve_next_to_the_document(repo: GitRepo, day) -> None:
    day(1)
    repo.commit(
        "chore: add",
        {"x.sh": "root\n", "docs/y.sh": "docs\n", "docs/a.md": "Run `x.sh`, then `y.sh`.\n"},
    )
    day(2)
    delete(repo, "x.sh", "docs/y.sh")
    assert pairs(repo.root) == {("docs/a.md", "docs/y.sh")}


def test_uncommitted_mentions(repo: GitRepo, day) -> None:
    day(1)
    repo.commit("chore: add", {"tool.py": "x\n", "README.md": "# Tools\n"})
    day(2)
    delete(repo, "tool.py")
    repo.write("README.md", "# Tools\n\nRun `tool.py`.\n")
    repo.write("NEW.md", "Run `tool.py`.\n")
    assert stale(repo.root) == []


def test_three_mentions_one_finding(repo: GitRepo, day) -> None:
    doc = "# Ops\n\nUse `ops/run.sh`.\n\nAgain `ops/run.sh`,\nand `ops/run.sh`.\n"
    day(1)
    repo.commit("docs: add", {"ops/run.sh": "echo\n", "README.md": doc})
    day(2)
    delete(repo, "ops/run.sh")
    (finding,) = stale(repo.root)
    assert finding.line == 3
    assert finding.message.endswith("after this mention was written (3 mentions).")


def test_document_renamed_from_the_mentioned_path(repo: GitRepo, day) -> None:
    day(1)
    repo.commit(
        "docs: runbook",
        {
            "runbook_v1.md": "# Ops\n\nThis is `runbook_v1.md`.\n",
            "README.md": "See `runbook_v1.md`.\n",
        },
    )
    day(2)
    repo.git("mv", "runbook_v1.md", "runbook.md")
    repo.commit("docs: rename runbook")
    assert pairs(repo.root) == {("README.md", "runbook_v1.md")}


def test_shallow_clone_and_ignored_paths(repo: GitRepo, day, tmp_path: Path) -> None:
    day(1)
    repo.commit(
        "chore: add",
        {
            "tool.py": "x\n",
            "build/out.txt": "o\n",
            "cache/a.bin": "a\n",
            "README.md": "Run `tool.py`, read `build/out.txt` and `cache/`.\n",
        },
    )
    day(2)
    delete(repo, "tool.py", "build/out.txt", "cache/a.bin")
    assert pairs(repo.root) == {
        ("README.md", "tool.py"),
        ("README.md", "build/out.txt"),
        ("README.md", "cache"),
    }
    repo.write(".gitignore", "build/\ncache/\n")
    assert pairs(repo.root) == {("README.md", "tool.py")}
    shallow = tmp_path / "shallow"
    repo.git("clone", "--quiet", "--depth", "1", repo.root.as_uri(), str(shallow))
    assert stale(shallow) == []


def test_reused_path_does_not_suggest_an_older_document(repo, day):
    day(1)
    repo.commit("docs: guide", {"guide.md": "v1"})
    day(2)
    repo.git("mv", "guide.md", "old.md")
    repo.commit("docs: archive")
    day(3)
    repo.commit("docs: replace", {"guide.md": "v2", "README.md": "See `guide.md`.\n"})
    day(4)
    delete(repo, "guide.md")
    (finding,) = stale(repo.root)
    assert "old.md" not in (finding.hint or "")
