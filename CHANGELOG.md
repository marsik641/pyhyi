# Changelog

User-visible changes of each release. Versions follow the policy in
[docs/releasing.md](docs/releasing.md). Notes for releases before 0.4.0 are on
[GitHub Releases](https://github.com/marsik641/pyhyi/releases).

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
