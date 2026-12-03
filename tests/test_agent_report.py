from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pyhyi import engine
from pyhyi.config import parse_config
from pyhyi.findings import Finding, Severity
from pyhyi.registry import load_rules
from pyhyi.rules.agent_report import AgentReport, is_agent_report_name

if TYPE_CHECKING:
    from conftest import GitRepo

HINT = (
    "Move lasting content into the project docs and delete the report, "
    "or link to it where it belongs."
)


def run(root: Path) -> list[Finding]:
    result = engine.run(root, parse_config({}), load_rules(plugins=False), select=["agent-report"])
    assert result.errors == []
    return result.findings


def paths(root: Path) -> set[str | None]:
    return {f.path for f in run(root)}


# --- names ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "docs/IMPLEMENTATION_SUMMARY.md",
        "a/b/FIXES-APPLIED.markdown",
        "notes/PHASE_2_COMPLETE.txt",
        "docs/AUDIT_REPORT.MD",
    ],
)
def test_agent_style_names(path: str) -> None:
    assert is_agent_report_name(path)


@pytest.mark.parametrize(
    "path",
    [
        "docs/SUMMARY.md",
        "docs/TODO.md",
        "docs/implementation_summary.md",
        "docs/Implementation_Summary.md",
        "docs/QUICK_START.md",
        "docs/FIX_NOTES.rst",
        "docs/FIX_NOTES.v2.md",
        "docs/FIX__NOTES.md",
    ],
)
def test_other_names(path: str) -> None:
    assert not is_agent_report_name(path)


# --- findings ---------------------------------------------------------------------


def test_report_added_once_and_never_linked(repo: GitRepo) -> None:
    sha = repo.commit(
        "docs: add summary",
        {"README.md": "# Project\n", "docs/IMPLEMENTATION_SUMMARY.md": "# Done\n"},
    )
    assert run(repo.root) == [
        Finding(
            rule="agent-report",
            message=(
                f"Review this agent-style report: added in {sha[:7]}, never updated, "
                "and nothing links to it."
            ),
            path="docs/IMPLEMENTATION_SUMMARY.md",
            key="docs/IMPLEMENTATION_SUMMARY.md",
            hint=HINT,
            severity=Severity.ADVICE,
        )
    ]
    assert AgentReport.default_enabled is False
    default = engine.run(repo.root, parse_config({}), load_rules(plugins=False))
    assert all(f.rule != "agent-report" for f in default.findings)


def test_second_commit_clears_the_report(repo: GitRepo) -> None:
    repo.commit("docs: add", {"docs/FIX_SUMMARY.md": "one\n"})
    assert paths(repo.root) == {"docs/FIX_SUMMARY.md"}
    repo.commit("docs: update", {"docs/FIX_SUMMARY.md": "two\n"})
    assert run(repo.root) == []


def test_links_and_code_mentions_clear_the_report(repo: GitRepo) -> None:
    repo.commit(
        "docs: add reports",
        {
            "README.md": (
                "See [the audit](docs/AUDIT_REPORT.md) and `docs/FIX_NOTES.md`.\n"
                "Prose naming REVIEW_NOTES.md is not a link.\n"
            ),
            "tool.py": 'STATUS = "notes/STATUS_REPORT.md"\n',
            "docs/AUDIT_REPORT.md": "audit\n",
            "docs/FIX_NOTES.md": "fix\n",
            "notes/STATUS_REPORT.md": "status\n",
            "docs/REVIEW_NOTES.md": "review\n",
        },
    )
    assert paths(repo.root) == {"docs/REVIEW_NOTES.md"}


def test_root_and_other_names_are_not_reported(repo: GitRepo) -> None:
    repo.commit(
        "docs: add",
        {
            "IMPLEMENTATION_SUMMARY.md": "root\n",
            "docs/SUMMARY.md": "- [Intro](intro.md)\n",
            "docs/TODO.md": "todo\n",
            "docs/implementation_summary.md": "lower\n",
            "docs/QUICK_START.md": "guide\n",
        },
    )
    assert run(repo.root) == []


def test_txt_and_upper_case_suffixes(repo: GitRepo) -> None:
    repo.commit(
        "docs: add",
        {"notes/BUILD_NOTES.txt": "notes\n", "docs/AUDIT_REPORT.MD": "audit\n"},
    )
    assert paths(repo.root) == {"notes/BUILD_NOTES.txt", "docs/AUDIT_REPORT.MD"}


def test_local_changes_and_files_outside_history(repo: GitRepo) -> None:
    repo.commit("docs: add", {"docs/FIX_SUMMARY.md": "one\n"})
    repo.write("docs/FIX_SUMMARY.md", "edited\n")
    repo.write("docs/NEW_REPORT.md", "untracked\n")
    repo.write("docs/STAGED_REPORT.md", "staged\n")
    repo.git("add", "docs/STAGED_REPORT.md")
    assert run(repo.root) == []


def test_shallow_clone_reports_nothing(repo: GitRepo, tmp_path: Path) -> None:
    repo.commit("docs: add", {"docs/IMPLEMENTATION_SUMMARY.md": "done\n"})
    repo.commit("chore: more", {"README.md": "# Project\n"})
    assert paths(repo.root) == {"docs/IMPLEMENTATION_SUMMARY.md"}
    shallow = tmp_path / "shallow"
    repo.git("clone", "--quiet", "--depth", "1", repo.root.as_uri(), str(shallow))
    assert run(shallow) == []


def test_moved_report_is_not_reported(repo: GitRepo) -> None:
    repo.commit("docs: add", {"IMPLEMENTATION_SUMMARY.md": "# Summary\n\nWork done.\n"})
    (repo.root / "docs").mkdir()
    repo.git("mv", "IMPLEMENTATION_SUMMARY.md", "docs/IMPLEMENTATION_SUMMARY.md")
    repo.commit("docs: archive the summary")
    assert run(repo.root) == []


# --- folders named in agent instructions ----------------------------------------------


@pytest.mark.parametrize(
    ("instructions", "text"),
    [
        ("AGENTS.md", "Save all reports to `reports/`.\n"),
        ("claude.md", "Reports go to ./reports/ only.\n"),
        ("GEMINI.md", "reports/  # agent reports\n"),
        (".github/copilot-instructions.md", "Write summaries into reports/.\n"),
        (".cursorrules", "Put reports in reports/\n"),
    ],
)
def test_folder_named_in_agent_instructions(repo: GitRepo, instructions: str, text: str) -> None:
    repo.commit(
        "docs: add",
        {instructions: text, "reports/HOOKS_AUDIT.md": "audit\n", "docs/FIX_REPORT.md": "fix\n"},
    )
    assert paths(repo.root) == {"docs/FIX_REPORT.md"}


@pytest.mark.parametrize(
    ("instructions", "text"),
    [
        ("AGENTS.md", "Keep `myreports/` tidy.\n"),
        ("AGENTS.md", "Save reports to `docs/reports/`.\n"),
        ("AGENTS.md", "Save reports to reports-old/ or `reports`.\n"),
        ("docs/AGENTS.md", "Save all reports to `reports/`.\n"),
    ],
)
def test_folder_not_named_in_agent_instructions(
    repo: GitRepo, instructions: str, text: str
) -> None:
    repo.commit("docs: add", {instructions: text, "reports/HOOKS_AUDIT.md": "audit\n"})
    assert paths(repo.root) == {"reports/HOOKS_AUDIT.md"}


def test_named_folder_covers_subfolders_but_not_the_docs_root(repo: GitRepo) -> None:
    repo.commit(
        "docs: add",
        {
            "AGENTS.md": (
                "- `docs/` holds the guides; `doc/` the API notes.\n"
                "- Save reports to `reports/` and designs to `docs/design/`.\n"
                "- Build notes go to `src/docs/`.\n"
            ),
            "reports/sub/HOOKS_AUDIT.md": "audit\n",
            "docs/design/UI_REVIEW.md": "review\n",
            "docs/architecture/PHASE_1_COMPLETE.md": "done\n",
            "docs/FIX_REPORT.md": "fix\n",
            "doc/API_NOTES.md": "notes\n",
            "src/docs/BUILD_NOTES.md": "notes\n",
        },
    )
    assert paths(repo.root) == {
        "docs/architecture/PHASE_1_COMPLETE.md",
        "docs/FIX_REPORT.md",
        "doc/API_NOTES.md",
    }
