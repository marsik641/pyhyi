"""Report the increase in findings between the merge base and a committed tip."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Collection
from dataclasses import replace
from pathlib import Path

from pyhyi import baseline, engine, git
from pyhyi.config import load_config
from pyhyi.context import MAX_TEXT_BYTES
from pyhyi.errors import ConfigError
from pyhyi.findings import Finding
from pyhyi.registry import BUILTIN_RULES
from pyhyi.snapshot import Snapshot, snapshots

# These rules already compute their own change relative to a base.
COMPARISONS = ("test-weakening", "complexity-growth")


def _groups(findings: list[Finding]) -> dict[baseline.Fingerprint, list[Finding]]:
    groups: dict[baseline.Fingerprint, list[Finding]] = defaultdict(list)
    for finding in findings:
        groups[baseline.fingerprint(finding)].append(finding)
    return groups


def _occurrences(findings: list[Finding], source: list[bytes]) -> dict[bytes, list[Finding]]:
    groups: dict[bytes, list[Finding]] = defaultdict(list)
    for finding in findings:
        if finding.line is not None and 1 <= finding.line <= len(source):
            groups[source[finding.line - 1]].append(finding)
    return groups


def _delta(
    previous: list[Finding], current: list[Finding], before: Snapshot, after: Snapshot
) -> list[Finding]:
    old = _groups(previous)
    extra: list[Finding] = []
    lines: dict[str, tuple[list[bytes], list[bytes]]] = {}
    for key, group in _groups(current).items():
        prior = old.get(key, [])
        increase = len(group) - len(prior)
        if increase <= 0:
            continue
        path = key[1]
        if not prior or path is None or group[0].line is None:
            extra.extend(group[:increase])
            continue

        # Match exact lines before assigning a location to an extra copy.
        # Equally plausible locations must not point the reviewer at an old line.
        if path not in lines:
            lines[path] = (
                (before.read(path, MAX_TEXT_BYTES) or b"").splitlines(),
                (after.read(path, MAX_TEXT_BYTES) or b"").splitlines(),
            )
        old_lines, new_lines = lines[path]
        old_counts = _occurrences(prior, old_lines)
        unmatched = []
        for source, occurrences in _occurrences(group, new_lines).items():
            matched = len(old_counts.get(source, []))
            for finding in occurrences[matched:]:
                unmatched.append(replace(finding, line=None) if matched else finding)
        if len(unmatched) == increase:
            extra.extend(unmatched)
        else:
            # Even the text of an old occurrence changed.
            extra.extend(replace(f, line=None) for f in group[:increase])
    return sorted(extra, key=Finding.sort_key)


def new_only(
    root: Path,
    ref: str,
    registry: engine.Registry,
    *,
    select: Collection[str] | None = None,
    ignore: Collection[str] = (),
) -> engine.Result:
    head = git.run_git(["rev-parse", "--verify", "HEAD^{commit}"], root).strip()
    base = git.comparison_base(root, ref, rule="--new-only", head=head)
    now = time.time()
    with snapshots(root, base, head) as (before, after):
        config = load_config(root, read=lambda path: before.read(path.name))
        engine.validate_config(config, registry)
        rules = engine.select_rules(registry, config, select=select, ignore=ignore)
        options = dict(config.rules)
        ordinary = []
        for rule in rules:
            if rule not in BUILTIN_RULES:
                raise ConfigError(f"--new-only does not support plugin rule {rule.id!r}")
            if rule.id in COMPARISONS:
                options[rule.id] = {**options.get(rule.id, {}), "base": base}
            else:
                ordinary.append(rule.id)
        config = replace(config, rules=options)
        previous = engine.run(root, config, registry, select=ordinary, snapshot=before, now=now)
        current = engine.run(
            root, config, registry, select=[rule.id for rule in rules], snapshot=after, now=now
        )
        current.errors[:0] = previous.errors
        current.skipped.update(previous.skipped)
        current.partial.update(previous.partial)
        failed = {error.rule for error in current.errors}
        current.findings = _delta(
            previous.findings, [f for f in current.findings if f.rule not in failed], before, after
        )
        current.comparison = {"base": base, "head": head}
        return current
