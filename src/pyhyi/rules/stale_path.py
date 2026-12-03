"""stale-path: Markdown code spans naming paths that git history shows were deleted later."""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from markdown_it import MarkdownIt

from pyhyi import git
from pyhyi.context import Context
from pyhyi.errors import ConfigError
from pyhyi.findings import Finding
from pyhyi.paths import PathMatcher
from pyhyi.rules.links import MARKDOWN_SUFFIXES
from pyhyi.rules.review import ReviewRule

# Documents that record a moment (changelogs, specs, plans, reports, dated
# notes) rather than instruct; matched case-insensitively.
HISTORICAL = (
    "CHANGELOG*", "CHANGES*", "HISTORY*", "NEWS*", "RELEASES*",
    "specs", "spec", "backlog", "decisions", "adr", "archive",
    "plans", "plan", "sessions", "old", "old-*", "old_*",
    "*summary*", "*report*", "*_complete*", "*-complete*",
    "*20??-??-??*", "*_20??????.*", "*-20??????.*",
)  # fmt: skip

_MARKDOWN = MarkdownIt("commonmark")
_NOT_A_PATH = re.compile(r"[\s*?\[$~<>]")
_SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")
# Line references: `:12`, `:12,15`, `:10-11`, and ranges with an en dash.
_LINE_SUFFIX = re.compile(r":\d+(?:[-\u2013,]\d+)*\Z")


def code_spans(text: str) -> Iterator[tuple[int, str]]:
    """Line number and content of each inline code span; code blocks have none."""
    for block in _MARKDOWN.parse(text):
        if block.type != "inline" or not block.map:
            continue
        # `content` keeps the block's line breaks, so the offset of a span in it
        # gives its line. Search spans in order: identical spans get their own.
        content, cursor = block.content, 0
        for token in block.children or ():
            if token.type != "code_inline":
                continue
            match = _span_source(token.markup, token.content).search(content, cursor)
            offset = 0
            if match:
                offset, cursor = content.count("\n", 0, match.start()), match.end()
            yield block.map[0] + 1 + offset, token.content


def _span_source(ticks: str, content: str) -> re.Pattern[str]:
    # CommonMark turned line breaks inside the span into spaces and may have
    # stripped one space at each end.
    body = "".join("[ \n]" if ch == " " else re.escape(ch) for ch in content)
    fence = re.escape(ticks)
    return re.compile(rf"(?<!`){fence}[ \n]?{body}[ \n]?{fence}(?!`)")


def candidate(span: str) -> str | None:
    """The path a code span names, or None if it does not look like a path."""
    text = span.strip()
    if not text or _NOT_A_PATH.search(text):
        return None
    text = _LINE_SUFFIX.sub("", text)  # `x.sh:12` is not a URL scheme
    if _SCHEME.match(text) or ("/" not in text and "." not in text):
        return None
    return text.rstrip("/") or None


def resolutions(path: str, document: str) -> dict[str, bool]:
    """Repository paths a mention may mean, each flagged when relative to the document.

    A bare name means a file next to the document; a path with `/` may also be
    relative to the repository root. Paths leaving the repository are dropped.
    """
    found: dict[str, bool] = {}
    if path.startswith("/"):
        found[posixpath.normpath(path.lstrip("/"))] = False
    else:
        found[posixpath.normpath(posixpath.join(posixpath.dirname(document), path))] = True
        if "/" in path and not path.startswith(("./", "../")):
            found.setdefault(posixpath.normpath(path), False)
    return {p: rel for p, rel in found.items() if p != ".." and not p.startswith("../")}


@dataclass(frozen=True)
class Mention:
    document: str
    line: int
    path: str
    relative: bool


@dataclass(frozen=True)
class Deleted:
    sha: str
    time: int
    directory: bool


def deleted(ctx: Context) -> dict[str, Deleted]:
    """Deleted files that do not exist now, and directories left with no files."""
    gone: dict[str, Deleted] = {}
    for path, (sha, time) in ctx.deleted_paths.items():
        if ctx.exists(path):
            continue
        gone.setdefault(path, Deleted(sha, time, directory=False))
        parent = posixpath.dirname(path)
        while parent and not ctx.exists(parent):
            known = gone.get(parent)
            if known is None or (known.directory and known.time < time):
                gone[parent] = Deleted(sha, time, directory=True)
            parent = posixpath.dirname(parent)
    return gone


class StalePath(ReviewRule):
    id = "stale-path"
    summary = (
        "Review Markdown mentions of paths that git history shows were deleted "
        "after the mention was written."
    )
    default_options: ClassVar = {"historical": list(HISTORICAL)}

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        super().__init__(options)
        patterns = self.options["historical"]
        if not all(isinstance(p, str) for p in patterns):
            raise ConfigError(f"rules.{self.id}.historical must be a list of strings")
        self.historical = PathMatcher(p.lower() for p in patterns)

    def check(self, ctx: Context) -> Iterator[Finding]:
        gone = deleted(ctx)
        if not gone:
            return
        mentions = list(self._mentions(ctx, gone))
        if not mentions:
            return
        ignored = git.ignored_paths(
            ctx.root,
            sorted({m.path + "/" if gone[m.path].directory else m.path for m in mentions}),
        )
        pairs: dict[tuple[str, str], list[Mention]] = defaultdict(list)
        known: set[tuple[str, str]] = set()
        for mention in mentions:
            pair = (mention.document, mention.path)
            written = ctx.blame_times(mention.document).get(mention.line)
            # An uncommitted line is written now, so also after the deletion.
            if written is None or written >= gone[mention.path].time:
                known.add(pair)
            else:
                pairs[pair].append(mention)
        for (document, path), found in pairs.items():
            if (
                (document, path) in known
                or path in ignored
                or path + "/" in ignored
                or ctx.renames.get(path) == document
            ):
                continue
            yield self._finding(ctx, found, gone[path])

    def _mentions(self, ctx: Context, gone: dict[str, Deleted]) -> Iterator[Mention]:
        for document in ctx.files:
            lower = document.lower()
            if not lower.endswith(MARKDOWN_SUFFIXES) or self.historical.match(lower):
                continue
            text = ctx.read_text(document)
            if not text or "`" not in text:
                continue
            for line, span in code_spans(text):
                path = candidate(span)
                if path is None:
                    continue
                options = resolutions(path, document)
                if any(ctx.exists(p) for p in options):
                    continue
                hits = [p for p in options if p in gone]
                if len(hits) == 1:
                    yield Mention(document, line, hits[0], options[hits[0]])

    def _finding(self, ctx: Context, found: list[Mention], gone: Deleted) -> Finding:
        first = found[0]
        count = f" ({len(found)} mentions)" if len(found) > 1 else ""
        hint = (
            "Update or remove the mention. If the document is a historical record, "
            "add it to the historical option."
        )
        renamed = ctx.renames.get(first.path)
        if renamed and ctx.exists(renamed):
            if first.relative:
                renamed = posixpath.relpath(renamed, posixpath.dirname(first.document) or ".")
            hint = f"Git history shows it was renamed: mention `{renamed}` instead."
        return self.finding(
            f"`{first.path}` was deleted in {gone.sha[:7]} after this mention was written{count}.",
            path=first.document,
            line=first.line,
            key=first.path,
            hint=hint,
        )
