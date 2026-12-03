# Rules

Run `pyhyi rules` for the list of available rules. Options go under
`[rules.<id>]` in `pyhyi.toml` or `[tool.pyhyi.rules.<id>]` in
`pyproject.toml`.

## Default rules

These six rules run unless the configuration or `--select` chooses others.
Their findings fail the check.

### commit-convention

Reports commit subjects that do not follow
[Conventional Commits](https://www.conventionalcommits.org/): `type(scope): description`,
optionally with `!` before the colon.

- Types are matched case-insensitively, as the specification requires.
- Merge commits and git's own `Revert "..."` subjects are skipped.
- `fixup!`, `squash!` and `amend!` commits are reported once a remote-tracking
  branch contains them. Local ones are left for `git rebase --autosquash`, and
  the commit message hook accepts them.

| Option | Default | Meaning |
| --- | --- | --- |
| `types` | feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert | Allowed types |
| `since` | none | A date such as `2026-01-31`; older commits are skipped |

### root-clutter

Reports files in the repository root other than well-known project files and
source code. Allowed are documentation and community files (README and its
translations such as `README-ja.md`, LICENSE, CHANGELOG, CONTRIBUTING, AGENTS,
`AGENT.md`, `SKILL.md`, SETUP, RELEASE, VERSIONING, `*_POLICY.md` and similar),
manifests and lockfiles, build and tool configuration (`*.toml`, `*.yml`,
`.*rc`, `Dockerfile`, `Makefile`, ...), coding agent configuration
(`.cursorrules`, `.mcp.json`, `llms.txt`), templates such as `.env.example`,
`*.example` and `*.template`, and source files. Names such as SETUP or RELEASE
are allowed only as text documents: `install.log` or `release.zip` is
reported. A stray report, dump, log, screenshot or committed `.env` is
reported.

| Option | Default | Meaning |
| --- | --- | --- |
| `allow` | `[]` | Extra glob patterns of allowed root files |

### tracked-artifact

Reports tool caches, dependency installs and OS or editor junk below the
repository root, both committed and untracked but not ignored by git. Files
directly in the root are left to `root-clutter`.

- Caches, reported anywhere: `__pycache__`, `.pytest_cache`, `.mypy_cache`,
  `.ruff_cache`, `.hypothesis`, `.tox`, `.nox`, `.ipynb_checkpoints`, `htmlcov`,
  `.parcel-cache`, `.turbo`.
- OS, editor and coverage files, reported anywhere: `.DS_Store`, `Thumbs.db`,
  `ehthumbs.db`, `desktop.ini`, `.coverage`, `.coverage.*`, `*.swp`, `*.swo`.
- Dependency installs and build output: `node_modules`, `.venv`, `.eggs`,
  `*.egg-info`, `.next`, `.nuxt`, `.svelte-kit`. Tools that resolve packages
  keep hand-made samples of them in their tests, so these are skipped below a
  directory named `test`, `tests`, `__tests__`, `spec`, `specs`, `e2e`,
  `fixture`, `fixtures`, `__fixtures__`, `testdata`, `test-data`, `test_data`,
  `example` or `examples`. A real install is told from a sample by a file its
  installer writes: `node_modules` is reported only with `.package-lock.json`,
  `.yarn-integrity`, `.modules.yaml`, `.yarn-state.yml`, `.pnpm/` or `.bin/`
  directly inside, `*.egg-info` only with `SOURCES.txt`, `.venv` only with
  `pyvenv.cfg`.

Directory names are matched exactly, file names and test directory names in
any letter case. A directory is reported once, at the topmost one, with the
number of its files. The hint for a committed finding gives the
`git rm -r --cached` command that removes it from git and keeps it on disk.

Not reported, because projects keep them on purpose:

- build output such as `dist/`, `build/`, `out/`, `target/` and `coverage/`,
  which can be sources or a deliberately committed build;
- logs, which can be test fixtures;
- `.env` files: secret scanners such as gitleaks check them, and Vite commits
  `.env.production` on purpose (a `.env` in the root is reported by
  `root-clutter`);
- shared editor settings in `.vscode/` and `.idea/`;
- large files;
- single `*.pyc` and `*.pyo` files: Python 3 writes bytecode only to
  `__pycache__`, so a single bytecode file is a sample.

The rule has no options. To keep an intended directory, skip it in
`per-path-ignores` with a pattern that matches the reported directory itself:
`vendor/node_modules` or `samples/**` does, `vendor/node_modules/**` does not.

```toml
[tool.pyhyi.per-path-ignores]
"samples/**" = ["tracked-artifact"]
"vendor/node_modules" = ["tracked-artifact"]
```

### broken-doc-link

Reports relative links in Markdown files that point to paths git does not
track. External URLs, pure anchors and links in code are ignored. The hint
names the new path when git history shows a rename or when only the letter
case differs; `pyhyi fix` can apply it (see [integrations](integrations.md)).
A link to a file that exists only locally is reported as untracked.

Links are resolved as repository paths, the way GitHub renders Markdown. Inside
a VitePress, MkDocs or Docusaurus site, found by its config file, a link that
is not a repository path is also resolved the way the site serves it: without
`.md`, with `.html`, to a folder with an index page, or as an absolute route
such as `/guide/api` or a static asset. The VitePress `srcDir` and a root
locale set up with `rewrites` are read from its config files. A link the site
cannot serve is reported as before.

Custom routes are not read: Docusaurus `routeBasePath` and locale prefixes,
`slug` and `id` in front matter, and pages generated at build time. For such a
site, turn the rule off for its source directory:

```toml
[tool.pyhyi.per-path-ignores]
"docs/**" = ["broken-doc-link"]
```

### stale-todo

Reports `TODO`, `FIXME`, `HACK` and `XXX` at the start of a comment when
`git blame` dates the line more than `max-age-days` ago. Uncommitted lines are
ignored.

Comments are recognized without parsing each language, so the rule stays on
the safe side:

- Python files are tokenized.
- Other files use the comment syntax of their type, found by suffix, by a
  well-known name such as `Makefile` or `.gitignore`, or by a `#!` first line.
  Files of other types, such as `.txt`, `.rst` or `.json`, have no comments.
- In Markdown and HTML only `<!-- -->` comments count, so a heading
  `# TODO list` is not a marker.
- Text in quotes closed on the same line is skipped, so `echo "# TODO"` is
  not a marker either.

| Option | Default | Meaning |
| --- | --- | --- |
| `markers` | TODO, FIXME, HACK, XXX | Words that mark debt |
| `max-age-days` | 14 | Allowed age in days |

### bad-suppression

Reports inline suppressions that give no reason, name no rules or name
unknown rules. A suppression without a reason is not applied.

## Opt-in review rules

These rules report advice: findings for a human to review. Advice is listed in
the report but on its own leaves the exit status at 0. Enable a rule with
`--select` or `select` in the configuration.

### agent-report

```sh
pyhyi check --select agent-report
```

Reports a report that an agent left below the repository root, such as
`docs/IMPLEMENTATION_SUMMARY.md` or `notes/FIXES_APPLIED.txt`: added in one
commit, never changed and never linked.

A file is a candidate when its suffix is `.md`, `.markdown` or `.txt` in any
letter case and its name without the suffix consists of two or more parts of
upper-case letters and digits joined by `_` or `-`, at least one of them a
report word: `SUMMARY`, `REPORT`, `IMPLEMENTATION`, `PLAN`, `NOTES`,
`ANALYSIS`, `FIX`, `FIXES`, `RESULTS`, `FINDINGS`, `PROGRESS`, `STATUS`,
`HANDOFF`, `COMPLETE`, `COMPLETED`, `CHECKLIST`, `AUDIT`, `REVIEW`, `CHANGES`,
`REFACTOR` or `REFACTORING`.

A candidate is reported when Git history has exactly one commit for the path,
the file has no local changes, and nothing references it. References come
from Python imports and string literals, literal JS/TS paths, Markdown links,
manifests, and Markdown code spans that name a single repository file. A bare
file name in Markdown prose is not a reference.

Not reported:

- files in the repository root, which `root-clutter` checks;
- lower-case names such as `import_report.md`: projects write such files on
  purpose;
- one-word names: `SUMMARY.md` is the table of contents of mdBook and GitBook,
  and `TODO.md` is a working list;
- files that Git history shows were moved to their path: someone kept them;
- files in a folder named by the agent instructions in the repository:
  `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, `.windsurfrules`,
  `.clinerules` in the root and `.github/copilot-instructions.md`, names in any
  letter case. When their text names a folder above the file with a trailing
  `/`, such as `reports/` or `./reports/`, the project keeps reports there on
  purpose. The folder covers its subfolders. A longer path does not name it:
  `myreports/` and `docs/reports/` do not name `reports/`. The root `docs/` and
  `doc/` do not count: naming them says where the documentation lives, not
  where reports go.

The rule uses committed history and produces nothing in shallow clones. It has
no options.

### dump-folder

```sh
pyhyi check --select dump-folder
```

Reports a directory that accumulates numbered dump, export, report or snapshot
files, each changed once, across several commits.

A detected reference to the directory or to a file in it clears the
candidate. References come from Python imports and string literals, literal
JS/TS paths, Markdown links, manifests, and Markdown code spans that name a
single repository file. Dynamic access and external consumers are not
visible, so review a candidate before deleting it. With the rule enabled in
configuration, `pytest --pyhyi` also clears a directory in which the test run
opened a file. The rule uses committed history and produces nothing in
shallow clones.

| Option | Default |
| --- | --- |
| `min-files` | 5 |
| `min-commits` | 3 |

### stale-doc

```sh
pyhyi check --select stale-doc
```

Reports a Python declaration quoted in Markdown, such as `PAGE_LIMIT = 20` or
`def search(query: str, limit: int = 20)`, that matched the linked source when
the document was last committed and differs at `HEAD`. The quote must be in a
paragraph that links to exactly one local Python file. Only unambiguous
module-level declarations are compared, and documents or sources with local
edits are skipped. The finding shows both versions.

With `file-history = true` the rule instead reports linked source files with
at least `min-commits` commits after the document's last edit, the latest of
them at least `min-days` days after it. This mode is for a manual review of
whole files.

| Option | Default |
| --- | --- |
| `file-history` | false |
| `min-days` | 30 |
| `min-commits` | 3 |

### stale-path

```sh
pyhyi check --select stale-path
```

Reports a Markdown document that names a deleted path in inline code. For
example, `docs/release.md` tells the reader to run `scripts/publish.sh`, and a
later commit deleted the script: the finding names that commit and, if Git saw
the file renamed, the path to mention instead.

A code span is a candidate when it has no spaces, wildcards, `$`, `~`, `<` or
`>`, is not a URL and contains `/` or `.`. A line reference such as `:12` or
`:10-14` and a trailing `/` are ignored. A path with `/` is looked up next to
the document and from the repository root (only next to the document if it
starts with `./` or `../`, only from the root if it starts with `/`). A bare
name, such as `deploy.sh`, is looked up next to the document only.

The mention is reported when nothing exists at the path now, exactly one
lookup is a file deleted in history or a directory whose files all were, and
`git blame` shows that the line was committed before the deletion. One finding
covers each document and deleted path, on the first mention, with the number
of mentions.

Skipped:

- mentions written in the deleting commit or later, which usually retell the
  deletion, and uncommitted ones. Such a mention also clears the earlier
  mentions of the same path in that document: its author already knew;
- paths that `.gitignore` now matches: they were moved out of Git, not removed;
- a document that Git history shows was renamed from the mentioned path;
- links, which `broken-doc-link` checks, code blocks and plain text;
- historical documents, listed in the `historical` option.

`historical` holds path patterns with the syntax of `exclude`, matched
regardless of case: a pattern without `/` matches a file or directory name at
any depth, and a directory covers everything in it. Setting the option
replaces the list; `historical = []` checks every document. The default:

```toml
[tool.pyhyi.rules.stale-path]
historical = [
    "CHANGELOG*", "CHANGES*", "HISTORY*", "NEWS*", "RELEASES*",
    "specs", "spec", "backlog", "decisions", "adr", "archive",
    "plans", "plan", "sessions", "old", "old-*", "old_*",
    "*summary*", "*report*", "*_complete*", "*-complete*",
    "*20??-??-??*", "*_20??????.*", "*-20??????.*",
]
```

The rule uses committed history and produces nothing in shallow clones.
Deletions made only in merge commits are not seen. A bare name that means a
file in the repository root is reported only from documents in the root.

| Option | Default |
| --- | --- |
| `historical` | the list above |

### complexity-growth

```sh
pyhyi check --select complexity-growth
pyhyi check --select complexity-growth --base origin/main
```

Needs Ruff on `PATH`. The rule scores each Python function with McCabe
complexity (Ruff C901) along the last `max-commits` first-parent commits up to
`HEAD`. It reports a function whose score rose in at least `min-increases`
separate commits, by at least `min-growth` in total, to at least
`min-complexity`. The finding lists the scores and commits.

Edits that keep the score continue the series; a lower score, a missing
function or an ambiguous definition ends it. Functions are matched by
qualified name within a file, across renames Git detects. Uncommitted edits
and sources that cannot be parsed are skipped; a shallow clone uses the
history it has. With `--base`, only functions
that grew relative to the merge base of the ref and `HEAD` are reported.

| Option | Default |
| --- | --- |
| `base` | none |
| `max-commits` | 50 |
| `min-increases` | 3 |
| `min-growth` | 5 |
| `min-complexity` | 12 |

### test-weakening

```sh
pyhyi check --select test-weakening
pyhyi check --select test-weakening --base origin/main
```

Without a base, the rule looks at the current test files, including untracked
ones, and reports unconditional `pytest.mark.skip` decorators and direct
`assert True` statements. Broad expectations such as
`pytest.raises(Exception)` are Ruff's B017 and PT011.

With a base, it compares each changed test file with its version at the merge
base of the ref and `HEAD`, which on a clean PR checkout is the whole PR. Git
pairs renamed files; both paths must pass `exclude`. Tests are paired by
unique name, `Class.method` for methods. A finding needs a concrete value that
the new assertion accepts and the old one rejected:

| Before | After | What the change admits |
| --- | --- | --- |
| `assert total == 120` | `assert total > 0` | An integer such as `1` |
| `assert status in {200, 201}` | `assert status in {200, 201, 404}` | `404` |
| `assert ready and valid` | `assert ready` | A ready result that fails validation |
| `with pytest.raises(ValueError)` | `with pytest.raises(Exception)` | Exceptions of other types from the same operation |

The value is searched for among integers, literals, membership and truth
values combined with `and`, `or` and `not`. Changing `== 120` to `== 100`
changes the contract in both directions and is not reported. Recognized
`unittest` assertions such as `self.assertEqual` and `self.assertIsNotNone`
take part in the same comparison.

The comparison also reports:

- a removed direct check;
- a broader built-in exception type or a removed message pattern;
- a newly added unconditional skip;
- a single assertion replaced in place by `assert True` while the rest of the
  test stays the same. The old assertion must use a name, or be a direct
  `self.assertEqual(actual, expected)` in a `unittest` method.

Only statements under unchanged control flow are compared, and unmatched or
ambiguous edits produce no finding. The example is about the assertion alone:
fixtures, other tests and custom operators can change what it means.
Snapshot and comparison findings have separate baseline keys, so a new lost
check in a test with a baselined one is still reported.

Test discovery follows pytest's defaults without running collection:
`test_*.py` and `*_test.py` files, top-level `test*` functions, methods of
plain `Test*` classes and of classes with a single directly imported
`unittest.TestCase` or `unittest.IsolatedAsyncioTestCase` base. Pytest
fixtures are skipped and `__test__ = False` is honored. Project-specific base
classes, class markers and conditional skips are not followed.

To run the comparison in `pytest --pyhyi`, select the rule and set its base in
the configuration. The CLI's `--base` overrides it. A missing ref or common
ancestor fails the check, so in shallow CI checkouts fetch enough history.

```toml
[tool.pyhyi]
select = ["test-weakening"]

[tool.pyhyi.rules.test-weakening]
base = "origin/main"
```
