# Changelog

User-visible changes of each release. Versions follow the policy in
[docs/releasing.md](docs/releasing.md). Notes for releases before 0.4.0 are on
[GitHub Releases](https://github.com/marsik641/pyhyi/releases).

## 0.8.0 - 2026-12-14

### Added

- `pyhyi check --base REF --new-only` reports findings introduced between
  the merge base and committed HEAD. Both trees use the merge base's
  configuration. The comparison ignores local changes and baseline files.
  It catches broken links in untouched documents when their targets disappear.
- JSON includes the compared commits in `summary.comparison`. An increase in
  identical findings is counted even when it cannot be attributed to a
  specific line. In that case the line is null.

### Scope

All twelve built-in rules support this mode. It rejects third-party rules
that could read the working tree. Test weakening and complexity growth run
once against the merge base. Existing commands keep their comparison behavior.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.7.0...v0.8.0

## 0.7.0 - 2026-12-14

### Added

- `pyhyi baseline --prune` removes resolved occurrences without accepting
  new ones. It preserves entries outside the checked scope and replaces the
  file atomically only after successful analysis.
- JSON findings include a stable `fingerprint` for matching occurrences
  across runs. `summary.skipped` and `summary.partial` explain gaps in
  history coverage. Text reports also list these limitations.

### Upgrading

Generated baseline files need no migration. Hand-edited entries must use
strings for rule IDs and keys, a path string or null, and positive integer
counts. Correct malformed entries before running the check. JSON consumers
should allow the new fields. Both format versions remain at 1.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.6.1...v0.7.0

## 0.6.1 - 2026-12-14

### Fixed

- Markdown rename hints and `fix` no longer redirect links through reused
  source, intermediate or destination paths. Incomplete history cannot
  establish a safe rename chain.
- A stale baseline count no longer suggests overwriting the baseline and
  accepting new issues. Only completed checks can mark entries as stale.
- `commit-convention` recognizes merges at a shallow clone boundary.
- Links served by MkDocs, VitePress and Docusaurus now count as references
  when checking for unlinked reports.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.6.0...v0.6.1

## 0.6.0 - 2026-12-03

### Added

- `tracked-artifact`, a default rule, reports caches, dependency installs and
  OS or editor junk below the repository root, committed or not ignored by
  git. Tool caches such as `__pycache__`, `.pytest_cache` and `.ruff_cache`,
  and files such as `.DS_Store`, `Thumbs.db`, `*.swp` and `.coverage`, are
  reported anywhere below the root. Dependency installs and build output such
  as `node_modules`, `.venv`, `*.egg-info` and `.next` are reported only when
  a file their installer writes is inside, and not below test, fixture or
  example folders, where tools keep samples of them. Each directory is
  reported once, with a `git rm -r --cached` hint when it is committed.
- `agent-report`, an opt-in review rule, reports a report that an agent left
  below the root, such as `docs/IMPLEMENTATION_SUMMARY.md`: an upper-case name
  with a report word, added in one commit, never changed and never linked.
  Files moved to their path and folders that the agent instructions name, such
  as `reports/` in `AGENTS.md`, are skipped.

### Changed

- `test-weakening` no longer compares two versions of a changed assertion,
  such as `assert total == 120` that became `assert total > 0`: the diff shows
  that change to the reviewer. Removed checks, a broader exception type, a
  removed message pattern, a check replaced by `assert True` and a new skip
  are reported as before.

### Upgrading

`tracked-artifact` runs by default, so a repository with committed caches or
dependency installs fails the check. Remove them with the hinted
`git rm -r --cached` command and add them to `.gitignore`, skip an intended
directory with `per-path-ignores`, or run `pyhyi baseline` to record what is
there now. Baseline entries for `test-weakening` comparison findings about a
changed assertion no longer match anything; `pyhyi baseline` drops them.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.5.0...v0.6.0

## 0.5.0 - 2026-12-03

### Breaking changes

- The `orphan-file` rule is removed. It guessed an abandoned module from words
  such as `backup` or `scratch` in its name, and such modules are often
  working scripts. A configuration that selects, ignores or configures it now
  fails with an unknown rule error, and `bad-suppression` reports inline
  suppressions that name it. Remove the rule from `select`, `ignore`,
  `per-path-ignores`, `[rules.orphan-file]` and suppressions, or pin
  `pyhyi==0.4.2` to keep it. For dead code, use the tools listed in
  [docs/linters.md](https://github.com/marsik641/pyhyi/blob/main/docs/linters.md).

### Added

- `stale-path`, an opt-in review rule, reports a Markdown document that names
  in inline code a path Git history shows was deleted after the line was
  written. The finding names the deleting commit and, when Git saw the file
  renamed, the path to mention instead. Mentions written in the deleting
  commit or later, links, code blocks and historical documents such as
  changelogs, specs, plans, reports and dated notes are skipped; the
  `historical` option sets that list. Enable it with `--select stale-path`.
- [docs/linters.md](https://github.com/marsik641/pyhyi/blob/main/docs/linters.md)
  lists Ruff and ESLint rules, dead-code and copy-paste tools, and a
  pre-commit setup to use next to pyhyi.

### Upgrading

Remove `orphan-file` from the configuration and suppressions as described
above. Its baseline entries no longer match anything; run `pyhyi baseline` to
drop them.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.4.2...v0.5.0

## 0.4.2 - 2026-12-03

### Fixed

- `root-clutter` allows more well-known root files: coding agent
  configuration (`.cursorrules` and other `.*rules`, `.mcp.json` and
  `*.mcp.json`, `.replit`, `llms.txt`), `AGENT.md`, `SKILL.md`, setup, release
  and versioning notes, `*_POLICY.md`, README translations such as
  `README-ja.md` or `README_pt-BR.md`, `VERSION`, templates (`*.example`,
  `*.sample`, `*.template`, `*.dist`), `*-lock.json`, and tool and platform
  configuration such as `pyrightconfig.json`, `railway.json` and `.htaccess`.
  Names such as SETUP or RELEASE are allowed only as text documents, so
  `install.log` or `release.zip` is still reported, and so are a committed
  `.env` and hidden JSON files such as `.credentials.json`.

### Upgrading

Findings this fix removes show up as stale baseline entries. Run
`pyhyi baseline` to shrink the baseline. `root-clutter` `allow` entries that
the defaults now cover can be removed.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.4.1...v0.4.2

## 0.4.1 - 2026-12-02

### Fixed

- Output is UTF-8 on every platform. On Windows, Python wrote piped output in
  the ANSI code page, and the Git hooks run Python with `-I`, which ignores
  `PYTHONUTF8`, so non-ASCII commit subjects and paths in hook messages came
  out garbled. Set `PYTHONIOENCODING` to choose another encoding. Installed
  hooks get the fix with the package, without reinstalling.
- `commit-convention` matches commit types case-insensitively, as the
  Conventional Commits specification requires. `Fix: x` and `FEAT(api): x` are
  accepted by the check and by the commit message hook.
- `broken-doc-link` resolves links inside VitePress, MkDocs and Docusaurus
  sites the way the site serves them: links without `.md` or with `.html`,
  folder index pages, absolute routes and static assets. The VitePress
  `srcDir` and a root locale set up with `rewrites` are read from its config
  files. Links outside a site, and links the site cannot serve, are reported as
  before.

### Upgrading

Findings these fixes remove show up as stale baseline entries. Run
`pyhyi baseline` to shrink the baseline. A `per-path-ignores` entry that turned
`broken-doc-link` off for a site's source directory can be removed unless the
site uses custom routes; docs/rules.md lists what is not read.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.4.0...v0.4.1

## 0.4.0 - 2026-11-26

### Breaking changes

- The `calculation-drift` rule is removed. A configuration that selects,
  ignores or configures it now fails with an unknown rule error, and
  `bad-suppression` reports inline suppressions that name it. Remove the rule
  from `select`, `ignore`, `per-path-ignores`, `[rules.calculation-drift]` and
  suppressions, or pin `pyhyi==0.3.1` to keep it.
- The `pyhyi replay` command is removed. Pin `pyhyi==0.3.1` to keep it.

### Changed

- `test-weakening` without a base no longer reports broad expectations such
  as `pytest.raises(Exception)` or `assertRaises(Exception)`. Ruff reports them
  as B017 and PT011. With a base, a narrower expectation that became broader is
  still reported.
- `stale-todo` takes the comment syntax from the file type: its suffix, a
  well-known name such as `Makefile`, or a `#!` first line. Files of other
  types, such as `.txt`, `.rst`, `.org` or `.json`, are no longer scanned.
- The README is shorter. Rule options and limits moved to
  [docs/rules.md](https://github.com/marsik641/pyhyi/blob/main/docs/rules.md),
  hook, pre-commit, GitHub Actions and pytest setup to
  [docs/integrations.md](https://github.com/marsik641/pyhyi/blob/main/docs/integrations.md).

### Fixed

- `git commit --fixup` works with the hooks again. The commit message hook
  accepts `fixup!`, `squash!` and `amend!` subjects, and `commit-convention`
  reports such commits only once a remote-tracking branch contains them. Before,
  the hook rejected the fixup, and the pre-commit check blocked every later
  commit until it was squashed.
- `stale-todo` no longer reports markers inside quoted text, such as
  `echo "# TODO"` in a shell script or `"// TODO"` in JavaScript, or `* TODO`
  list items in `.rst` and `.org` files.
- The pre-push hook no longer rechecks a branch's whole history when it is
  pushed to a URL as a new branch. Commits that any remote already has are
  skipped.

### Upgrading

Findings that the changed rules no longer produce show up as stale baseline
entries. Run `pyhyi baseline` to shrink the baseline. For sites built with
MkDocs, VitePress or Docusaurus, see the `broken-doc-link` notes in
docs/rules.md: links without `.md` and site routes are reported as broken.

**Full changelog**: https://github.com/marsik641/pyhyi/compare/v0.3.1...v0.4.0
