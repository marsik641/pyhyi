"""broken-doc-link inside VitePress, MkDocs and Docusaurus sites."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from pyhyi import engine
from pyhyi.config import parse_config
from pyhyi.registry import load_rules

if TYPE_CHECKING:
    from conftest import GitRepo

    from pyhyi.findings import Finding


def findings(repo: GitRepo) -> list[Finding]:
    config = parse_config({})
    result = engine.run(repo.root, config, load_rules(plugins=False), select=["broken-doc-link"])
    assert not result.errors
    return result.findings


def broken(repo: GitRepo) -> list[tuple[str | None, str | None]]:
    return [(f.path, f.key) for f in findings(repo)]


def links(*targets: str) -> str:
    return "".join(f"[link]({target})\n" for target in targets)


def test_vitepress_links(repo: GitRepo) -> None:
    repo.commit(
        "docs: site",
        {
            "site/.vitepress/config.ts": "export default { title: 'Example' }\n",
            "site/guide/setup.md": "",
            "site/guide/nested/index.md": "",
            "site/guide/empty/notes.txt": "",
            "site/public/logo.png": "",
            "site/guide/intro.md": links(
                "./setup",
                "setup#install",
                "setup.html",
                "/guide/setup",
                "/guide/setup?tab=1",
                "/guide/setup.html",
                "/guide/nested/",
                "/logo.png",
                "./absent",
                "/guide/absent",
                "/guide/empty/",
                "/guide/empty",
            ),
        },
    )
    assert broken(repo) == [
        ("site/guide/intro.md", "./absent"),
        ("site/guide/intro.md", "/guide/absent"),
        ("site/guide/intro.md", "/guide/empty/"),
        ("site/guide/intro.md", "/guide/empty"),
    ]


def test_vitepress_src_dir_and_root_locale(repo: GitRepo) -> None:
    repo.commit(
        "docs: site",
        {
            "web/.vitepress/config.ts": (
                "import { shared } from './config/shared'\nexport default { ...shared }\n"
            ),
            "web/.vitepress/config/shared.ts": (
                "export const shared = {\n"
                "  srcDir: 'src',\n"
                "  rewrites: {\n"
                "    'en/:rest*': ':rest*',\n"
                "  },\n"
                "}\n"
            ),
            "web/src/en/guide/setup.md": "",
            "web/src/fr/guide/setup.md": "",
            "web/src/public/logo.png": "",
            "web/src/en/index.md": links(
                "./guide/setup",
                "/guide/setup",
                "/en/guide/setup",
                "/fr/guide/setup",
                "/logo.png",
                "/guide/absent",
                "/fr/guide/absent",
            ),
            "web/README.md": links("/guide/setup"),
        },
    )
    assert broken(repo) == [
        ("web/README.md", "/guide/setup"),
        ("web/src/en/index.md", "/guide/absent"),
        ("web/src/en/index.md", "/fr/guide/absent"),
    ]


@pytest.mark.parametrize(
    "config",
    [
        "export default { srcDir: 'src' }\n// srcDir: 'pages'\n",
        "export default { srcDir: '../../outside' }\n",
    ],
)
def test_vitepress_unclear_src_dir_is_ignored(repo: GitRepo, config: str) -> None:
    repo.commit(
        "docs: site",
        {
            "docs/.vitepress/config.mts": config,
            "docs/src/guide.md": "",
            "docs/intro.md": links("/src/guide"),
            "docs/src/index.md": links("/guide"),
        },
    )
    assert broken(repo) == [("docs/src/index.md", "/guide")]


def test_vitepress_unclear_root_locale_is_ignored(repo: GitRepo) -> None:
    repo.commit(
        "docs: site",
        {
            ".vitepress/config.js": (
                "export default { rewrites: { 'en/:rest*': ':rest*', 'de/:rest*': ':rest*' } }\n"
            ),
            "en/setup.md": "",
            "en/index.md": links("/setup", "/en/setup"),
        },
    )
    assert broken(repo) == [("en/index.md", "/setup")]


def test_mkdocs_links(repo: GitRepo) -> None:
    repo.commit(
        "docs: site",
        {
            "mkdocs.yml": "site_name: Example\nnav:\n  - index.md\n",
            "docs/setup.md": "",
            "docs/guides/README.md": "",
            "docs/guides/advanced.md": "",
            "docs/index.md": links(
                "setup",
                "setup.html",
                "/guides/",
                "/guides/advanced",
                "absent",
                "/absent",
            ),
        },
    )
    assert broken(repo) == [("docs/index.md", "absent"), ("docs/index.md", "/absent")]


@pytest.mark.parametrize(
    ("name", "config", "expected"),
    [
        ("mkdocs.yml", "docs_dir: site-src\n", ["docs"]),
        ("mkdocs.yaml", 'docs_dir: "site-src"  # pages\n', ["docs"]),
        ("mkdocs.yml", "docs_dir: 'site-src'\n", ["docs"]),
        ("mkdocs.yml", "docs_dir: site-src # pages\r\n", ["docs"]),
        ("mkdocs.yml", "site_name: Example\n", ["site-src"]),
        ("mkdocs.yml", "docs_dir:\n", ["site-src"]),
        ("mkdocs.yml", "extra:\n  docs_dir: site-src\n", ["site-src"]),
        ("mkdocs.yml", "docs_dir: !ENV [DOCS_DIR, site-src]\n", ["docs", "site-src"]),
        ("mkdocs.yml", "docs_dir: site-src\ndocs_dir: docs\n", ["docs", "site-src"]),
        ("mkdocs.yml", "docs_dir: ../outside\n", ["docs", "site-src"]),
    ],
)
def test_mkdocs_docs_dir(repo: GitRepo, name: str, config: str, expected: list[str]) -> None:
    repo.commit(
        "docs: site",
        {
            name: config,
            "docs/setup.md": "",
            "docs/index.md": links("setup"),
            "site-src/setup.md": "",
            "site-src/index.md": links("setup"),
        },
    )
    assert broken(repo) == [(f"{folder}/index.md", "setup") for folder in expected]


def test_docusaurus_links(repo: GitRepo) -> None:
    repo.commit(
        "docs: site",
        {
            "web/docusaurus.config.ts": "export default { title: 'Example' }\n",
            "web/docs/tutorial/basics.mdx": "",
            "web/docs/tutorial/index.mdx": "",
            "web/src/pages/markdown-page.md": "",
            "web/static/img/logo.png": "",
            "web/static/notes.md": "",
            "web/docs/intro.md": links(
                "./tutorial/basics",
                "/docs/intro",
                "/docs/tutorial/",
                "/markdown-page",
                "/img/logo.png",
                "/docs/absent",
                "/img/absent.png",
                "/notes",
            ),
            "web/blog/post.md": links("../docs/intro"),
            "web/README.md": links("/docs/intro"),
        },
    )
    assert broken(repo) == [
        ("web/README.md", "/docs/intro"),
        ("web/docs/intro.md", "/docs/absent"),
        ("web/docs/intro.md", "/img/absent.png"),
        ("web/docs/intro.md", "/notes"),
    ]


def test_links_leaving_the_site_are_unchanged(repo: GitRepo) -> None:
    repo.commit(
        "docs: site",
        {
            "mkdocs.yml": "site_name: Example\n",
            "CONTRIBUTING.md": "",
            "guide/start.md": "",
            "docs/setup.md": "",
            "docs/index.md": links("../CONTRIBUTING", "../guide/start"),
            "README.md": links("docs/setup"),
        },
    )
    assert broken(repo) == [
        ("README.md", "docs/setup"),
        ("docs/index.md", "../CONTRIBUTING"),
        ("docs/index.md", "../guide/start"),
    ]


def test_nested_site_wins(repo: GitRepo) -> None:
    repo.commit(
        "docs: sites",
        {
            "mkdocs.yml": "site_name: Example\n",
            "docs/guide/shared.md": "",
            "docs/app/.vitepress/config.ts": "export default {}\n",
            "docs/app/guide/own.md": "",
            "docs/app/guide/index.md": links("/guide/own", "/guide/shared"),
        },
    )
    assert broken(repo) == [("docs/app/guide/index.md", "/guide/shared")]


def test_untracked_site_config_is_ignored(repo: GitRepo) -> None:
    repo.commit(
        "docs: pages",
        {"site/guide/setup.md": "", "site/guide/intro.md": links("/guide/setup")},
    )
    repo.write("site/.vitepress/config.ts", "export default {}\n")
    assert broken(repo) == [("site/guide/intro.md", "/guide/setup")]


def test_site_never_adds_findings(repo: GitRepo) -> None:
    repo.commit("docs: old page", {"docs/old.md": "x"})
    repo.git("mv", "docs/old.md", "docs/new.md")
    repo.commit(
        "docs: pages",
        {
            "docs/setup.md": "",
            "docs/index.md": links("setup", "old.md", "Setup.md", "absent", "/setup"),
            "site/guide/setup.md": "",
            "site/public/logo.png": "",
            "site/guide/intro.md": links("setup", "/guide/setup", "/logo.png", "/guide/Setup"),
            "web/docs/intro.mdx": "",
            "web/static/img/logo.png": "",
            "web/docs/next.md": links("intro", "/docs/intro", "/img/logo.png", "/docs/absent"),
            "README.md": links("docs/setup", "/guide/setup"),
        },
    )

    def keyed(items: list[Finding]) -> list[tuple[object, ...]]:
        return [(f.path, f.line, f.key, f.message, f.hint) for f in items]

    without = keyed(findings(repo))
    repo.commit(
        "docs: site configs",
        {
            "mkdocs.yml": "site_name: Example\n",
            "site/.vitepress/config.ts": "export default {}\n",
            "web/docusaurus.config.js": "module.exports = {}\n",
        },
    )
    with_sites = keyed(findings(repo))
    assert set(with_sites) < set(without)
    assert [f for f in without if f in with_sites] == with_sites
    assert [(f[0], f[2]) for f in with_sites] == [
        ("README.md", "docs/setup"),
        ("README.md", "/guide/setup"),
        ("docs/index.md", "old.md"),
        ("docs/index.md", "Setup.md"),
        ("docs/index.md", "absent"),
        ("site/guide/intro.md", "/guide/Setup"),
        ("web/docs/next.md", "/docs/absent"),
    ]


@pytest.mark.parametrize(
    ("config", "prefix"),
    [
        ("mkdocs.yml", "/"),
        ("docs/.vitepress/config.ts", "/"),
        ("docusaurus.config.js", "/docs/"),
    ],
)
def test_site_routes_protect_reports(repo, config, prefix):
    repo.commit(
        "docs: site",
        {
            config: "",
            "docs/index.md": links(
                "AUDIT_REPORT", "FIX_NOTES.html", prefix + "STATUS_REPORT", "PLAN_SUMMARY.md"
            ),
            "docs/AUDIT_REPORT.md": "",
            "docs/FIX_NOTES.md": "",
            "docs/STATUS_REPORT.md": "",
            "docs/PLAN_SUMMARY.md": "",
            "docs/BUILD_REPORT.md": "[Self](BUILD_REPORT)\n",
        },
    )
    result = engine.run(
        repo.root,
        parse_config({}),
        load_rules(plugins=False),
        select=["agent-report", "broken-doc-link"],
    )
    assert not result.errors
    assert [(f.rule, f.path) for f in result.findings] == [("agent-report", "docs/BUILD_REPORT.md")]
