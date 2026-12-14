from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pyhyi import __version__
from pyhyi.cli import main
from pyhyi.errors import ConfigError
from pyhyi.rules import Rule
from pyhyi.rules.suppression import BadSuppression

if TYPE_CHECKING:
    from conftest import GitRepo

BAD_LINE = "x = 1  # pyhyi: ignore[no-such-rule] sample\n"


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_args_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: pyhyi" in capsys.readouterr().out


def test_module_entry_point() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "pyhyi", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert __version__ in result.stdout


def test_check_clean_repo(repo: GitRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("chore: init", {"a.py": "x = 1\n"})
    assert main(["check", str(repo.root)]) == 0
    assert capsys.readouterr().out == "No issues found.\n"


def test_check_reports_issues(repo: GitRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("chore: init", {"src/a.py": BAD_LINE})
    assert main(["check", str(repo.root / "src")]) == 1
    out = capsys.readouterr().out
    assert "src/a.py:1: bad-suppression: Suppression names unknown rule(s): no-such-rule" in out
    assert "    hint: " in out
    assert out.endswith("Found 1 issue.\n")


def test_check_json(repo: GitRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("chore: init", {"a.py": BAD_LINE})
    assert main(["check", str(repo.root), "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == 1
    assert data["summary"]["issues"] == 1
    assert data["findings"][0]["path"] == "a.py"
    assert data["findings"][0]["line"] == 1
    assert data["errors"] == []


def test_check_select_ignore(repo: GitRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("chore: init", {"a.py": BAD_LINE})
    assert main(["check", str(repo.root), "--ignore", "bad-suppression"]) == 0
    assert main(["check", str(repo.root), "--select", "nope"]) == 2
    assert "unknown rule(s): nope" in capsys.readouterr().err


def test_baseline_then_check(repo: GitRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.commit("chore: init", {"a.py": BAD_LINE})
    assert main(["baseline", str(repo.root)]) == 0
    assert "Recorded 1 issue in .pyhyi-baseline.json." in capsys.readouterr().out
    assert (repo.root / ".pyhyi-baseline.json").is_file()

    assert main(["check", str(repo.root)]) == 0
    assert capsys.readouterr().out == "No issues found. (1 baselined)\n"

    assert main(["check", str(repo.root), "--no-baseline"]) == 1
    capsys.readouterr()

    repo.write("a.py", "x = 1\n")
    assert main(["check", str(repo.root)]) == 0
    out = capsys.readouterr().out
    assert "1 baseline entry no longer occurs" in out


def test_config_error_exits_2(repo: GitRepo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("pyhyi.toml", "bogus = true\n")
    assert main(["check", str(repo.root)]) == 2
    assert "pyhyi: error: pyhyi.toml: unknown key(s): bogus" in capsys.readouterr().err


def test_plugin_config_error_preserves_json_and_later_rules(repo, capsys, monkeypatch):
    class BrokenPlugin(Rule):
        id = "a-plugin"

        def check(self, ctx):
            raise ConfigError("invalid plugin setting")

    registry = {rule.id: rule for rule in [BrokenPlugin, BadSuppression]}
    monkeypatch.setattr("pyhyi.cli.load_rules", lambda: registry)
    repo.commit("test: sample", {"sample.py": BAD_LINE})
    assert main(["check", str(repo.root), "--format", "json"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert [f["rule"] for f in report["findings"]] == ["bad-suppression"]
    assert [e["rule"] for e in report["errors"]] == ["a-plugin"]
    assert "invalid plugin setting" in report["errors"][0]["traceback"]


def test_not_a_repo(tmp_path: Path, git_env: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(tmp_path)]) == 2
    assert "not inside a git work tree" in capsys.readouterr().err


def test_missing_path(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "definitely/not/here"]) == 2
    assert "path does not exist" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("io_encoding", "expected"),
    [("", "нет/такой/папки".encode()), ("cp1252:strict", b"???/?????/?????")],
    ids=["default", "explicit"],
)
def test_output_is_utf8_unless_pythonioencoding_says_otherwise(
    monkeypatch: pytest.MonkeyPatch, io_encoding: str, expected: bytes
) -> None:
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stderr", stream)
    monkeypatch.setenv("PYTHONIOENCODING", io_encoding)
    assert main(["check", "нет/такой/папки"]) == 2
    stream.flush()
    assert expected in stream.buffer.getvalue()


def test_rules_lists_builtins(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rules"]) == 0
    assert "bad-suppression" in capsys.readouterr().out


@pytest.mark.parametrize("merge", [False, True])
def test_shallow_boundary_uses_actual_parent_count(repo, tmp_path, merge):
    repo.commit("chore: base")
    if merge:
        repo.git("checkout", "-q", "-b", "feature")
        repo.commit("feat: side", {"side.py": ""})
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "-m", "Merge feature into main", "feature")
    else:
        repo.commit("Merge feature into main")
    shallow = tmp_path / "shallow"
    repo.git("clone", "--quiet", "--depth", "1", repo.root.as_uri(), str(shallow))
    for root in (repo.root, shallow):
        assert main(["check", str(root), "--select", "commit-convention"]) == (0 if merge else 1)


def test_cleanup_hint_never_accepts_new_issues(repo, capsys):
    repo.commit("chore: start", {"old.log": "old\n"})
    assert main(["baseline", str(repo.root)]) == 0
    repo.git("mv", "old.log", "new.log")
    capsys.readouterr()
    for flags in ([], ["--select", "root-clutter"]):
        assert main(["check", str(repo.root), *flags]) == 1
        report = capsys.readouterr().out
        assert "new.log" in report
        assert "1 baseline entry no longer occurs" in report
        assert "`pyhyi baseline`" not in report
    assert main(["baseline", str(repo.root)]) == 0
    assert main(["check", str(repo.root)]) == 0


def test_json_fingerprint_survives_line_moves_and_counts_duplicates(repo, capsys):
    repo.commit("docs: links", {"README.md": "[link](missing)\n"})
    args = ["check", str(repo.root), "--select", "broken-doc-link", "--format", "json"]
    assert main(args) == 1
    first = json.loads(capsys.readouterr().out)
    fp = first["findings"][0]["fingerprint"]
    assert fp == "sha256:938d1e56bc226af38dee14082470903e1b81650bff7db4d9baa481c64d160bea"
    repo.write("README.md", "\n[link](missing)\n[again](missing)\n[new](other)\n")
    assert main(args) == 1
    current = json.loads(capsys.readouterr().out)
    a, b, c = current["findings"]
    assert a["fingerprint"] == b["fingerprint"] == fp
    assert c["fingerprint"] != fp


def test_history_limitations_in_json_and_text(repo, tmp_path, capsys):
    repo.commit("chore: base")
    repo.commit("invalid")
    shallow = tmp_path / "shallow"
    repo.git("clone", "--quiet", "--depth", "1", repo.root.as_uri(), str(shallow))
    args = ["check", str(shallow), "--select", "commit-convention,root-clutter,agent-report"]
    assert main([*args, "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["rules"] == ["agent-report", "commit-convention", "root-clutter"]
    assert data["summary"]["skipped"] == {"agent-report": "shallow clone"}
    assert data["summary"]["partial"] == {"commit-convention": "shallow clone"}
    assert main(args) == 1
    text = capsys.readouterr().out
    assert "agent-report: skipped (shallow clone)" in text
    assert "commit-convention: partial (shallow clone)" in text
