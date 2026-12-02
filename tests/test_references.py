from pyhyi.config import load_config
from pyhyi.context import Context
from pyhyi.references import referenced_paths


def referenced(repo):
    return referenced_paths(Context(repo.root, load_config(repo.root)))


def test_python_imports_and_js_paths_are_references(repo):
    repo.commit(
        "feat: modules",
        {
            "src/pkg/backup_alpha.py": "x = 1",
            "src/pkg/obsolete_beta.py": "x = 2",
            "web/scratch_old.ts": "export const x = 1",
            "web/scratch_used.ts": "export const x = 2",
            "src/pkg/api.py": "from . import backup_alpha",
            "web/current.ts": 'export { x } from "./scratch_used.js"',
        },
    )
    assert referenced(repo) == {"src/pkg/backup_alpha.py", "web/scratch_used.ts"}
    repo.write("README.md", "[source](web/scratch_old.ts)")
    assert referenced(repo) == {
        "src/pkg/backup_alpha.py",
        "web/scratch_old.ts",
        "web/scratch_used.ts",
    }


def test_markdown_code_spans_name_repository_files(repo):
    repo.commit(
        "feat: add sample modules",
        {
            "notes/helpers/backup_grid.py": "pass",
            "pkg/scratch_curve.ts": "export {}",
            "examples-old/backup_grid.py": "pass",
            "pkg/obsolete_table.py": "pass",
            "notes/guide.md": (
                "Run `helpers/backup_grid.py` to draw a grid.\n\n"
                "See also ``pkg/scratch_curve.ts``.\n\n"
                "<!-- Example: `pkg/obsolete_table.py` -->\n\n"
                "```text\nSee `pkg/obsolete_table.py`.\n```\n"
            ),
        },
    )
    assert referenced(repo) == {"notes/helpers/backup_grid.py", "pkg/scratch_curve.ts"}


def test_ambiguous_code_span_names_no_file(repo):
    repo.commit("feat: modules", {"pkg/backup_grid.py": "pass", "notes/pkg/backup_grid.py": "pass"})
    repo.write("notes/guide.md", "See `pkg/backup_grid.py`.")
    assert referenced(repo) == set()
    repo.write("notes/guide.md", "See `./pkg/backup_grid.py`.")
    assert referenced(repo) == {"notes/pkg/backup_grid.py"}
