"""Baseline: known findings that do not fail the check.

Legacy repositories start with hundreds of findings. `pyhyi baseline` records
them; afterwards only new findings fail, and the baseline can be shrunk as
issues get fixed. Entries are matched by (rule, path, key) with counts, so
moving code around inside a file does not invalidate them.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from pathlib import Path

from pyhyi.errors import PyhyiError
from pyhyi.findings import Finding

VERSION = 1

Fingerprint = tuple[str, str | None, str]


def fingerprint(finding: Finding) -> Fingerprint:
    key = finding.key if finding.key is not None else finding.message
    return (finding.rule, finding.path, key)


def load(path: Path) -> Counter[Fingerprint] | None:
    """Read a baseline file; None if it does not exist."""
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise PyhyiError(f"cannot read baseline {path.name}: {exc}") from exc
    return _parse(path, raw)


def _parse(path: Path, raw: bytes) -> Counter[Fingerprint]:
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise PyhyiError(f"cannot read baseline {path.name}: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise PyhyiError(f"{path.name}: unsupported baseline format (expected version {VERSION})")
    counter: Counter[Fingerprint] = Counter()
    entries = data.get("findings", [])
    if not isinstance(entries, list):
        raise PyhyiError(f"{path.name}: expected a list of findings")
    for entry in entries:
        try:
            rule, file, key = entry["rule"], entry["path"], entry["key"]
            if not isinstance(rule, str) or not isinstance(key, str):
                raise ValueError("invalid rule or key")
            if file is not None and not isinstance(file, str):
                raise ValueError("invalid path")
            fp = (rule, file, key)
            count = entry.get("count", 1)
            if isinstance(count, bool) or not isinstance(count, int) or count < 1:
                raise ValueError("count must be a positive integer")
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise PyhyiError(f"{path.name}: malformed entry {entry!r}") from exc
        counter[fp] += count
    return counter


def dump(path: Path, findings: Iterable[Finding]) -> None:
    _write(path, Counter(fingerprint(f) for f in findings))


def _write(path: Path, counter: Counter[Fingerprint]) -> None:
    entries = [
        {"rule": rule, "path": file, "key": key, "count": count}
        for (rule, file, key), count in sorted(
            counter.items(), key=lambda item: (item[0][0], item[0][1] or "", item[0][2])
        )
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump({"version": VERSION, "findings": entries}, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def apply(
    findings: Iterable[Finding],
    known: Counter[Fingerprint],
    active_rules: Collection[str],
    *,
    ignored: Callable[[str, str], bool] | None = None,
) -> tuple[list[Finding], list[Finding], int]:
    """Split findings into (new, baselined) and count stale baseline entries.

    Only entries of rules that actually ran are counted as stale, so running a
    subset of rules does not make the rest of the baseline look fixed.
    """
    remaining = Counter(known)
    new: list[Finding] = []
    baselined: list[Finding] = []
    for finding in findings:
        fp = fingerprint(finding)
        if remaining[fp] > 0:
            remaining[fp] -= 1
            baselined.append(finding)
        else:
            new.append(finding)
    stale = sum(
        count
        for (rule, file, _), count in remaining.items()
        if rule in active_rules and not (file is not None and ignored and ignored(rule, file))
    )
    return new, baselined, stale


def prune(
    path: Path,
    findings: Iterable[Finding],
    completed: Collection[str],
    *,
    ignored: Callable[[str, str], bool] | None = None,
) -> int:
    """Remove only proven surplus counts. Leave the file intact on failure."""
    if not path.is_file() or path.is_symlink():
        raise PyhyiError(f"expected a regular baseline file: {path.name}")
    original = path.read_bytes()
    known = _parse(path, original)
    current = Counter(fingerprint(f) for f in findings)
    kept: Counter[Fingerprint] = Counter()
    for fp, count in known.items():
        rule, file, _ = fp
        checked = rule in completed and not (file is not None and ignored and ignored(rule, file))
        remaining = min(count, current[fp]) if checked else count
        if remaining:
            kept[fp] = remaining
    removed = known.total() - kept.total()
    if removed:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            scratch = Path(temp.name)
        try:
            _write(scratch, kept)
            shutil.copymode(path, scratch)
            if path.is_symlink() or path.read_bytes() != original:
                raise PyhyiError(f"baseline changed during cleanup: {path.name}")
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)
    return removed
