"""Committed comparisons against the merge base, including unchanged consumers."""

import json

import pytest

from pyhyi.cli import main


def compare(repo, capsys, base, *flags, code=0):
    args = ["check", str(repo.root), "--base", base, "--new-only", "--format", "json"]
    assert main([*args, *flags]) == code
    out = capsys.readouterr()
    assert "commits only" in out.err
    data = json.loads(out.out)
    assert data["errors"] == []
    return data


def test_deleted_target_breaks_untouched_readme(repo, capsys):
    base = repo.commit(
        "feat: setup",
        {
            "debug.log": "legacy",
            "scripts/deploy.sh": "echo OK\n",
            "README.md": "[Deploy](scripts/deploy.sh)\n",
        },
    )
    repo.git("rm", "scripts/deploy.sh")
    head = repo.commit("chore: retire script")
    data = compare(repo, capsys, base, code=1)
    assert data["summary"]["comparison"] == {"base": base, "head": head}
    (issue,) = data["findings"]
    assert (issue["rule"], issue["path"], issue["line"]) == ("broken-doc-link", "README.md", 1)
    assert compare(repo, capsys, base, "--ignore", "broken-doc-link")["findings"] == []
    assert compare(repo, capsys, head)["findings"] == []
    assert main(["check", str(repo.root), "--base", base]) == 1
    assert "debug.log" in capsys.readouterr().out


def test_merge_base_config_and_dirty_worktree(repo, capsys):
    base = repo.commit("chore: settings", {"pyhyi.toml": 'select = ["root-clutter"]\n'})
    repo.git("branch", "topic")
    repo.commit(
        "chore: update policy", {"pyhyi.toml": 'ignore = ["root-clutter"]\n', "new.log": ""}
    )
    repo.git("switch", "-q", "topic")
    head = repo.commit(
        "chore: add log",
        {
            "pyhyi.toml": 'ignore = ["root-clutter"]\n',
            "new.log": "bad",
            ".pyhyi-baseline.json": json.dumps(
                {
                    "version": 1,
                    "findings": [
                        {
                            "rule": "root-clutter",
                            "path": "new.log",
                            "key": "Unexpected file in the repository root: new.log",
                        }
                    ],
                }
            ),
        },
    )
    repo.git("rm", "new.log")
    repo.write("pyhyi.toml", "invalid TOML")
    repo.write("draft.log", "local")
    repo.write("staged.log", "local")
    repo.git("add", "staged.log")
    known = repo.root / ".pyhyi-baseline.json"
    original = known.read_bytes()
    status = repo.git("status", "--porcelain")
    data = compare(repo, capsys, "main", code=1)
    assert [f["path"] for f in data["findings"]] == ["new.log"]
    assert data["summary"]["rules"] == ["root-clutter"]
    assert data["summary"]["comparison"] == {"base": base, "head": head}
    assert data["summary"]["baselined"] == 0
    assert repo.git("status", "--porcelain") == status
    assert repo.git("rev-parse", "HEAD").strip() == head
    assert known.read_bytes() == original
    assert (repo.root / "pyhyi.toml").read_text() == "invalid TOML"


def test_duplicate_inserted_before_existing_link(repo, capsys):
    base = repo.commit("docs: links", {"README.md": "[old](gone)\n"})
    repo.commit("docs: shift", {"README.md": "# Heading\n\n[old](gone)\n"})
    assert compare(repo, capsys, base)["findings"] == []
    repo.commit("docs: duplicate", {"README.md": "[new](gone)\n\n[old](gone)\n"})
    (new,) = compare(repo, capsys, base, code=1)["findings"]
    assert new["line"] == 1
    repo.commit("docs: rewrite", {"README.md": "[one](gone)\n[two](gone)\n"})
    (ambiguous,) = compare(repo, capsys, base, code=1)["findings"]
    assert ambiguous["line"] is None
    assert ambiguous["fingerprint"] == new["fingerprint"]
    repo.commit("docs: identical copies", {"README.md": "[old](gone)\n\n[old](gone)\n"})
    (identical,) = compare(repo, capsys, base, code=1)["findings"]
    assert identical["line"] is None


def test_rename_keeps_path_in_identity(repo, capsys):
    base = repo.commit("chore: log", {"old.log": "abc\n"})
    repo.git("mv", "old.log", "new.log")
    repo.commit("chore: move")
    assert [f["path"] for f in compare(repo, capsys, base, code=1)["findings"]] == ["new.log"]


def test_committed_ignore_files_and_remaining_defaults(repo, capsys, monkeypatch):
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2005-01-01T00:00:00Z")
    base = repo.commit("bad old message", {"old.py": "# TODO: old\n"})
    repo.commit(
        "bad new message",
        {
            "src/cache.swp": "",
            "src/code.py": "# TODO: new\nx = 1  # pyhyi: ignore[unknown] example\n",
        },
    )
    repo.commit("chore: ignore", {"src/.gitignore": "*.swp\n"})
    repo.write("src/.gitignore", "")
    repo.write("src/code.py", "")
    data = compare(repo, capsys, base, code=1)
    assert sorted(f["rule"] for f in data["findings"]) == [
        "bad-suppression",
        "commit-convention",
        "stale-todo",
        "tracked-artifact",
    ]
    artifact = next(f for f in data["findings"] if f["rule"] == "tracked-artifact")
    assert "already covers" in artifact["hint"]


def test_no_usable_base(repo, capsys):
    repo.commit("chore: base")
    args = ["check", str(repo.root), "--new-only"]
    assert main(args) == 2
    assert "requires --base" in capsys.readouterr().err
    assert main([*args, "--base", "missing"]) == 2
    assert "cannot resolve base" in capsys.readouterr().err
    repo.git("switch", "--orphan", "other")
    repo.commit("chore: unrelated")
    assert main([*args, "--base", "main"]) == 2
    assert "no merge base" in capsys.readouterr().err


def test_comparison_rules_run_once_against_commits(repo, capsys):
    def code(score):
        checks = "".join(f"    if x == {i}: return {i}\n" for i in range(score - 1))
        return f"def work(x):\n{checks}    return -1\n"

    test = "def test_value():\n    assert value == 12\n"
    base = repo.commit("feat: setup", {"src.py": code(7), "test_work.py": test})
    for score in (9, 11, 14):
        repo.commit("feat: more checks", {"src.py": code(score)})
    repo.commit("test: relax", {"test_work.py": "def test_value():\n    assert True\n"})
    repo.write("test_work.py", test)
    data = compare(repo, capsys, base, "--select", "complexity-growth,test-weakening")
    assert data["summary"]["advice"] == 2
    assert [f["rule"] for f in data["findings"]] == ["complexity-growth", "test-weakening"]
    assert "replaced" in data["findings"][1]["message"]


def test_history_advice_and_local_edits(repo, capsys, monkeypatch):
    stamp = "2001-01-01T00:00:00Z"
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_DATE", stamp)
    base = repo.commit(
        "docs: guide",
        {
            "README.md": "The [code](api.py) has `X = 1`. See `outdated.py`.\n",
            "api.py": "X = 1\n",
            "outdated.py": "",
            "docs/FIX_NOTES.md": "previous\n",
        },
    )
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2001-01-05T00:00:00Z")
    repo.git("rm", "outdated.py")
    repo.commit("feat: update", {"api.py": "X = 2\n", "docs/API_REPORT.md": "new\n"})
    for n in range(5):
        repo.commit("chore: export", {f"archive/report-{n}.csv": "col\n"})
    repo.write("README.md", "local")
    repo.write("api.py", "X = 1\n")
    repo.write("docs/API_REPORT.md", "changed locally")
    repo.write(".gitignore", "outdated.py\n")
    repo.write(".git/info/exclude", "outdated.py\n")
    data = compare(repo, capsys, base, "--select", "agent-report,dump-folder,stale-doc,stale-path")
    assert sorted(f["rule"] for f in data["findings"]) == [
        "agent-report",
        "dump-folder",
        "stale-doc",
        "stale-path",
    ]


def test_incomplete_history_is_visible(repo, tmp_path, capsys):
    repo.commit("feat: initial")
    repo.commit("docs: update")
    shallow = tmp_path / "shallow"
    repo.git("clone", "--quiet", "--depth", "1", repo.root.as_uri(), str(shallow))
    args = ["check", str(shallow), "--base", "HEAD", "--new-only", "--format", "json"]
    assert main([*args, "--select", "agent-report,commit-convention"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["skipped"] == {"agent-report": "shallow clone"}
    assert data["summary"]["partial"] == {"commit-convention": "shallow clone"}


@pytest.mark.parametrize("base_config", ["not toml", 'select = ["unknown-rule"]'])
def test_invalid_base_configuration_is_an_error(repo, capsys, base_config):
    base = repo.commit("chore: broken", {"pyhyi.toml": base_config})
    repo.commit("chore: valid", {"pyhyi.toml": ""})
    assert main(["check", str(repo.root), "--new-only", "--base", base]) == 2
    assert "pyhyi.toml" in capsys.readouterr().err


def test_ambiguous_merge_base_is_an_error(repo, capsys):
    start = repo.commit("chore: base")
    tree = repo.git("rev-parse", "HEAD^{tree}").strip()
    left = repo.commit("chore: left")
    right = repo.git("commit-tree", tree, "-p", start, "-m", "chore: right").strip()
    tip = repo.git("commit-tree", tree, "-p", right, "-p", left, "-m", "merge right").strip()
    other = repo.git("commit-tree", tree, "-p", left, "-p", right, "-m", "merge left").strip()
    repo.git("merge", "--ff-only", tip)
    assert main(["check", str(repo.root), "--new-only", "--base", other]) == 2
    assert "single merge base" in capsys.readouterr().err


def test_common_clock_and_base_failure(repo, capsys, monkeypatch):
    from pyhyi.rules.todos import StaleTodo

    base = repo.commit("chore: base")
    head = repo.commit("feat: tip")
    runs = []

    def inspect(self, ctx):
        runs.append((ctx.revision, ctx.now))
        if ctx.revision == base:
            raise RuntimeError("base failed")
        yield self.finding("cannot establish novelty")

    monkeypatch.setattr(StaleTodo, "check", inspect)
    args = ["check", str(repo.root), "--new-only", "--base", base, "--format", "json"]
    assert main(args) == 2
    data = json.loads(capsys.readouterr().out)
    assert [revision for revision, _ in runs] == [base, head]
    assert runs[0][1] == runs[1][1]
    assert data["errors"][0]["rule"] == "stale-todo"
    assert not data["findings"]


def test_plugin_that_could_read_local_files_is_rejected(repo, capsys, monkeypatch):
    from pyhyi.rules import Rule

    class Local(Rule):
        id = "local"

    repo.commit("chore: base")
    monkeypatch.setattr("pyhyi.cli.load_rules", lambda: {Local.id: Local})
    assert main(["check", str(repo.root), "--new-only", "--base", "HEAD"]) == 2
    assert "plugin rule" in capsys.readouterr().err


def test_comparison_respects_inline_suppressions(repo, capsys):
    base = repo.commit("chore: base")
    repo.commit(
        "docs: links",
        {
            "with spaces.md": "[link](gone) <!-- pyhyi: ignore[broken-doc-link] example -->\n",
        },
    )
    result = compare(repo, capsys, base, "--select", "broken-doc-link")
    assert result["summary"]["suppressed"] == 1
    assert not result["findings"]
