import json
from collections import Counter
from pathlib import Path

import pytest

from pyhyi import baseline
from pyhyi.cli import main
from pyhyi.errors import PyhyiError
from pyhyi.findings import Finding
from pyhyi.rules import Rule


def f(rule: str = "r", path: str | None = "a.txt", message: str = "m", **kw) -> Finding:
    return Finding(rule=rule, message=message, path=path, **kw)


def test_fingerprint_ignores_line_and_prefers_key() -> None:
    assert baseline.fingerprint(f(line=1)) == baseline.fingerprint(f(line=99))
    assert baseline.fingerprint(f(key="k")) == ("r", "a.txt", "k")


def test_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "baseline.json"
    findings = [f(), f(line=5), f(rule="other", path=None, message="repo-level")]
    baseline.dump(path, findings)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == baseline.VERSION
    assert data["findings"][0] == {"rule": "other", "path": None, "key": "repo-level", "count": 1}
    assert baseline.load(path) == Counter(
        {("r", "a.txt", "m"): 2, ("other", None, "repo-level"): 1}
    )


def test_dump_is_lf_and_unicode(tmp_path: Path) -> None:
    path = tmp_path / "b.json"
    baseline.dump(path, [f(path="данные.txt")])
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    assert "данные.txt" in raw.decode("utf-8")


def test_load_missing_returns_none(tmp_path: Path) -> None:
    assert baseline.load(tmp_path / "nope.json") is None


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"version": 99, "findings": []}',
        '{"version": 1, "findings": [{"rule": "r"}]}',
        '{"version": 1, "findings": [{"rule": "r", "path": null, "key": "k", "count": 0}]}',
    ],
)
def test_load_rejects_bad_files(tmp_path: Path, content: str) -> None:
    path = tmp_path / "b.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(PyhyiError):
        baseline.load(path)


def test_apply_counts_and_stale() -> None:
    known = Counter({("r", "a.txt", "m"): 2, ("r", "gone.txt", "m"): 1, ("skipped", None, "x"): 4})
    findings = [f(), f(), f(), f(path="new.txt")]
    new, old, stale = baseline.apply(findings, known, active_rules={"r"})
    assert len(old) == 2
    assert [x.path for x in new] == ["a.txt", "new.txt"]
    # gone.txt was fixed; "skipped" did not run, so it is not reported as stale
    assert stale == 1


def test_prune_keeps_unchecked_rules_and_limits_counts(tmp_path):
    path = tmp_path / "known.json"
    fixed, fewer, more = f(message="fixed"), f(message="fewer"), f(message="more")
    missing, disabled = f(rule="missing"), f(rule="disabled")
    baseline.dump(path, [fixed, *[fewer] * 3, more, more, missing, disabled])
    now = [fewer, fewer, *[more] * 3, f(message="new")]
    assert baseline.prune(path, now, {"r"}) == 2
    assert baseline.load(path) == Counter(
        map(baseline.fingerprint, [fewer, fewer, more, more, missing, disabled])
    )
    before = path.read_bytes()
    assert baseline.prune(path, now, {"r"}) == 0
    assert path.read_bytes() == before


def test_prune_write_failure_preserves_baseline(tmp_path, monkeypatch):
    path = tmp_path / "known.json"
    baseline.dump(path, [f()])
    before = path.read_bytes()

    def fail(source, target):
        raise OSError("cannot replace")

    monkeypatch.setattr(baseline.os, "replace", fail)
    with pytest.raises(OSError, match="cannot replace"):
        baseline.prune(path, [], {"r"})
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_prune_never_accepts_new_issues(repo, capsys):
    repo.commit("chore: start", {"old.log": "old\n", "pyhyi.toml": 'baseline = "ci/known.json"\n'})
    path = repo.root / "ci/known.json"
    args = ["baseline", str(repo.root)]
    assert main([*args, "--prune"]) == 2
    assert not path.exists()
    assert main(args) == 0
    repo.git("mv", "old.log", "new.log")
    assert main([*args, "--prune"]) == 0
    assert json.loads(path.read_bytes())["findings"] == []
    capsys.readouterr()
    assert main(["check", str(repo.root)]) == 1
    assert "new.log" in capsys.readouterr().out


def test_prune_preserves_skipped_and_disabled_entries(repo, tmp_path):
    repo.commit(
        "docs: report",
        {
            "pyhyi.toml": 'select = ["agent-report", "root-clutter", "broken-doc-link"]\n',
            "docs/AUDIT_REPORT.md": "# Audit\n",
            "README.md": "[missing](missing)\n",
            "old.log": "",
        },
    )
    assert main(["baseline", str(repo.root)]) == 0
    repo.git("rm", "old.log")
    repo.commit(
        "chore: disable links", {"pyhyi.toml": 'select = ["agent-report", "root-clutter"]\n'}
    )
    shallow = tmp_path / "shallow"
    repo.git("clone", "--quiet", "--depth", "1", repo.root.as_uri(), str(shallow))
    assert main(["baseline", str(shallow), "--prune"]) == 0
    entries = json.loads((shallow / ".pyhyi-baseline.json").read_bytes())["findings"]
    assert [entry["rule"] for entry in entries] == ["agent-report", "broken-doc-link"]


def test_prune_refuses_analysis_errors(repo, monkeypatch):
    class Crash(Rule):
        id = "crash"

        def check(self, ctx):
            raise RuntimeError("failed")

    repo.commit("chore: initial", {"old.log": ""})
    assert main(["baseline", str(repo.root)]) == 0
    path = repo.root / ".pyhyi-baseline.json"
    before = path.read_bytes()
    repo.git("rm", "old.log")
    monkeypatch.setattr("pyhyi.cli.load_rules", lambda: {Crash.id: Crash})
    assert main(["baseline", str(repo.root), "--prune"]) == 2
    assert path.read_bytes() == before


def test_prune_keeps_entries_outside_checked_paths(repo, capsys):
    repo.commit("chore: base", {"a.log": "", "b.log": "", "c.log": ""})
    assert main(["baseline", str(repo.root)]) == 0
    repo.write(
        "pyhyi.toml", 'exclude = ["a.log"]\n[per-path-ignores]\n"b.log" = ["root-clutter"]\n'
    )
    repo.git("rm", "c.log")
    capsys.readouterr()
    assert main(["check", str(repo.root)]) == 0
    assert "1 baseline entry no longer occurs" in capsys.readouterr().out
    assert main(["baseline", str(repo.root), "--prune"]) == 0
    entries = json.loads((repo.root / ".pyhyi-baseline.json").read_bytes())["findings"]
    assert [entry["path"] for entry in entries] == ["a.log", "b.log"]
