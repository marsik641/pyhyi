# Linters next to pyhyi

pyhyi checks the repository: its layout, its history and the links between
files. A linter checks the code inside the files. pyhyi does not repeat linter
rules, so enable the ones below next to it.

## Ruff

For Python, add these rules to the Ruff configuration in `pyproject.toml`:

```toml
[tool.ruff.lint]
extend-select = ["ERA001", "T20", "S110", "BLE001", "B017", "PT011", "C901", "ARG"]
```

| Rule | What it reports |
| --- | --- |
| `ERA001` | Commented-out code. |
| `T20` | `print` and `pprint` calls left in the code. |
| `S110`, `BLE001` | An exception swallowed by `except: pass`, and `except Exception` that catches too much. |
| `B017`, `PT011` | A test that expects any `Exception`, or a too broad `pytest.raises` without `match`. pyhyi's [`test-weakening`](rules.md#test-weakening) reports a change that made an expectation broader. |
| `C901` | A function above the complexity threshold, `max-complexity` (10). pyhyi's [`complexity-growth`](rules.md#complexity-growth) reports a function whose complexity keeps growing commit by commit. |
| `ARG` | Unused function arguments. |

Unused imports (`F401`) are in Ruff's default rule set already.

## ESLint

For JavaScript and TypeScript, enable `no-unused-vars`, `no-console`,
`no-empty` and `complexity`. The recommended set has `no-unused-vars` and
`no-empty`; add the other two. In TypeScript, the core `no-unused-vars`
reports false errors, so use `@typescript-eslint/no-unused-vars` instead. The
typescript-eslint recommended set turns the core rule off and its own on:

```js
// eslint.config.js
import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig({
  files: ["**/*.{js,ts}"],
  extends: [js.configs.recommended, tseslint.configs.recommended],
  rules: {
    "no-console": "error",
    complexity: "error",
  },
});
```

Without TypeScript, leave out `typescript-eslint`. The default `complexity`
threshold is 20; pass `["error", { max: 10 }]` to match Ruff's.

## Dead code

[vulture](https://github.com/jendrikseipp/vulture) finds unused Python code.
pyhyi has no adapter for it: frameworks call code dynamically through routes,
fixtures, plugins and settings, so most of its findings are uncertain. Only
unused arguments and unreachable code get full confidence, and Ruff's `ARG`
already reports the arguments. Run vulture by hand, keep a whitelist of code it
cannot see being used (`vulture --make-whitelist`), and review the rest. Do
not fail CI on it.

[knip](https://knip.dev) finds unused files, exports and dependencies in
JavaScript and TypeScript projects. It works from the project's entry files:
check that it found them, or configure them, before trusting its report.

## Copy-paste

[jscpd](https://github.com/kucherenko/jscpd) finds duplicated blocks of code in
many languages. Set the size threshold and ignored paths in its config file.

## pre-commit

Run Ruff and pyhyi together with [pre-commit](https://pre-commit.com). Replace
`<version>` with the release tag you want:

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: <version>
    hooks:
      - id: ruff-check
      - id: ruff-format
  - repo: https://github.com/marsik641/pyhyi
    rev: <version>
    hooks:
      - id: pyhyi
```

The commit message hook and its setup are in [integrations](integrations.md).
