"""agent-report: agent-style report files below the root, added once and never linked."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import PurePosixPath

from pyhyi.context import Context
from pyhyi.findings import Finding
from pyhyi.rules.review import ReviewRule

SUFFIXES = (".md", ".markdown", ".txt")

# At least one part of the name must be one of these words.
REPORT_WORDS = frozenset(
    {
        "SUMMARY", "REPORT", "IMPLEMENTATION", "PLAN", "NOTES", "ANALYSIS", "FIX",
        "FIXES", "RESULTS", "FINDINGS", "PROGRESS", "STATUS", "HANDOFF", "COMPLETE",
        "COMPLETED", "CHECKLIST", "AUDIT", "REVIEW", "CHANGES", "REFACTOR", "REFACTORING",
    }
)  # fmt: skip

# Agent instruction files, matched case-insensitively. A folder they name is
# where the project keeps such reports on purpose.
INSTRUCTIONS = frozenset(
    {
        "agents.md", "claude.md", "gemini.md", ".cursorrules", ".windsurfrules",
        ".clinerules", ".github/copilot-instructions.md",
    }
)  # fmt: skip

# Naming the documentation folder says where the docs live, not where reports go.
DOC_FOLDERS = frozenset({"docs", "doc"})

# Upper-case words and digits joined by `_` or `-`: `IMPLEMENTATION_SUMMARY`.
_NAME = re.compile(r"[A-Z0-9]+(?:[_-][A-Z0-9]+)+")
_PARTS = re.compile(r"[_-]")


def is_agent_report_name(path: str) -> bool:
    """Whether the file name looks like a report an agent wrote, such as `FIXES_APPLIED.md`."""
    file = PurePosixPath(path)
    if file.suffix.lower() not in SUFFIXES:
        return False
    stem = file.stem
    return bool(_NAME.fullmatch(stem)) and not REPORT_WORDS.isdisjoint(_PARTS.split(stem))


def named_folder(path: str, instructions: list[str]) -> bool:
    """Whether agent instructions name a folder above the file, as `reports/` or `./reports/`.

    The mention must not be the tail of a longer path: `myreports/` and
    `docs/reports/` do not name `reports/`. The root `docs/` and `doc/` do not
    count.
    """
    for parent in PurePosixPath(path).parents:
        folder = str(parent)
        if folder == ".":
            break
        if folder in DOC_FOLDERS:
            continue
        mention = re.compile(r"(?<![\w./-])(?:\./)?" + re.escape(folder) + "/")
        if any(mention.search(text) for text in instructions):
            return True
    return False


class AgentReport(ReviewRule):
    id = "agent-report"
    summary = (
        "Review agent-style report files outside the root that were added once "
        "and are never linked."
    )

    def check(self, ctx: Context) -> Iterator[Finding]:
        # Cheap checks first: ctx.referenced reads every source file.
        once = [
            path
            for path in ctx.files
            if "/" in path
            and is_agent_report_name(path)
            and len(ctx.file_history.get(path, ())) == 1
            and path not in ctx.changed
        ]
        if not once:
            return
        moved = set(ctx.renames.values())
        instructions = [
            ctx.read_text(path) or "" for path in ctx.all_files if path.lower() in INSTRUCTIONS
        ]
        for path in once:
            if path in moved or named_folder(path, instructions) or path in ctx.referenced:
                continue
            sha = ctx.file_history[path][0][0]
            yield self.finding(
                f"Review this agent-style report: added in {sha[:7]}, never updated, "
                "and nothing links to it.",
                path=path,
                key=path,
                hint=(
                    "Move lasting content into the project docs and delete the report, "
                    "or link to it where it belongs."
                ),
            )
