"""Static documentation sites and the links they serve beyond plain repository paths.

VitePress, MkDocs and Docusaurus sites are found by their config files. Configs
are never run or fully parsed: only `srcDir` and a root-locale rewrite are read
from VitePress files and `docs_dir` from `mkdocs.yml`, each with a regular
expression. An unclear value is not used.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass

_SCRIPT = r"(?:js|ts|mjs|mts|cjs|cts)"
_VITEPRESS = re.compile(rf"(?:(.*)/)?\.vitepress/config\.{_SCRIPT}")
_VITEPRESS_FILE = re.compile(rf"\.{_SCRIPT}$")
_MKDOCS = re.compile(r"(?:(.*)/)?mkdocs\.ya?ml")
_DOCUSAURUS = re.compile(r"(?:(.*)/)?docusaurus\.config\.(?:js|ts|mjs|cjs)")
_SRC_DIR = re.compile(r"""srcDir\s*:\s*['"]([^'"]+)['"]""")
_ROOT_LOCALE = re.compile(r"""['"]([\w-]+)/:rest\*['"]\s*:\s*['"]:rest\*['"]""")
_DOCS_DIR = re.compile(r"^docs_dir[ \t]*:(.*)$", re.M)
_QUOTED = re.compile(r"""(['"])([^'"\\]*)\1(?:\s+#.*)?""")
_COMMENT = re.compile(r"(?:^|\s+)#.*$")
# Characters that start a YAML tag, anchor, alias, flow collection or block scalar.
_YAML_INDICATORS = "!&*[]{}|>%@`,"

TextReader = Callable[[str], str | None]


def _join(*parts: str) -> str:
    """Normalized repository path; "." is the repository root."""
    return posixpath.normpath(posixpath.join(".", *parts))


def _leaves(path: str) -> bool:
    return path == ".." or path.startswith(("../", "/"))


def _inside(path: str, folder: str) -> bool:
    return folder == "." or path == folder or path.startswith(folder + "/")


def _depth(folder: str) -> int:
    return 0 if folder == "." else folder.count("/") + 1


@dataclass(frozen=True)
class DocSite:
    generator: str  # "vitepress", "mkdocs" or "docusaurus"
    project: str  # folder with the config file
    pages: tuple[str, ...]  # folders the site renders Markdown pages from
    static: str | None = None  # folder served as is from the site root
    locale: str | None = None  # VitePress locale folder served from the site root

    def page_root(self, path: str) -> str | None:
        """The deepest page folder that contains `path`."""
        roots = [root for root in self.pages if _inside(path, root)]
        return max(roots, key=_depth) if roots else None

    def candidates(
        self, path: str, files: Collection[str], *, absolute: bool, folder: bool
    ) -> Iterator[str]:
        """Yield existing files that can serve the given route.

        `path` is the link resolved by `local_path`: repository-relative for a
        relative link, the route without its leading slash for an absolute one.
        `folder` is true when the link ends with a slash.
        """
        bases = self._route_bases(path) if absolute else (".",)
        for base in bases:
            for candidate in self._page_files(_join(base, path), folder=folder):
                if candidate in files and self.page_root(candidate) is not None:
                    yield candidate
        if absolute and self.static is not None:
            static = _join(self.static, path)
            if static in files:
                yield static

    def _route_bases(self, route: str) -> tuple[str, ...]:
        if self.generator == "docusaurus":
            section = route.split("/", 1)[0]
            if section in ("docs", "blog"):
                return (self.project,)
            return (_join(self.project, "src", "pages"),)
        root = self.pages[0]
        return (root, _join(root, self.locale)) if self.locale else (root,)

    def _page_files(self, path: str, *, folder: bool) -> Iterator[str]:
        """Files the site may render for a page path."""
        if not folder:
            yield path
            yield path + ".md"
            if self.generator == "docusaurus":
                yield path + ".mdx"
            if path.endswith(".html"):
                yield path.removesuffix(".html") + ".md"
        yield _join(path, "index.md")
        if self.generator == "docusaurus":
            yield _join(path, "index.mdx")
        if self.generator == "mkdocs":
            yield _join(path, "README.md")


def site_of(sites: Iterable[DocSite], path: str) -> DocSite | None:
    """The site whose deepest page folder contains the document `path`."""
    best: DocSite | None = None
    depth = -1
    for site in sites:
        root = site.page_root(path)
        if root is not None and _depth(root) > depth:
            best, depth = site, _depth(root)
    return best


def find_sites(files: Iterable[str], read_text: TextReader) -> tuple[DocSite, ...]:
    """Documentation sites configured by tracked `files`."""
    files = sorted(files)
    sites: dict[tuple[str, str], DocSite] = {}
    for path in files:
        site: DocSite | None = None
        if match := _VITEPRESS.fullmatch(path):
            site = _vitepress(_join(match[1] or "."), files, read_text)
        elif match := _MKDOCS.fullmatch(path):
            site = _mkdocs(_join(match[1] or "."), read_text(path))
        elif match := _DOCUSAURUS.fullmatch(path):
            project = _join(match[1] or ".")
            pages = tuple(_join(project, name) for name in ("docs", "blog", "src/pages"))
            site = DocSite("docusaurus", project, pages, static=_join(project, "static"))
        if site is not None:
            sites.setdefault((site.generator, site.project), site)
    return tuple(sites.values())


def _vitepress(project: str, files: Iterable[str], read_text: TextReader) -> DocSite:
    config = _join(project, ".vitepress") + "/"
    src_dirs: set[str] = set()
    locales: set[str] = set()
    for path in files:
        if path.startswith(config) and _VITEPRESS_FILE.search(path):
            text = read_text(path) or ""
            src_dirs.update(_SRC_DIR.findall(text))
            locales.update(_ROOT_LOCALE.findall(text))
    root = project
    if len(src_dirs) == 1:
        source = _join(project, *src_dirs)
        if not _leaves(source):
            root = source
    locale = locales.pop() if len(locales) == 1 else None
    return DocSite("vitepress", project, (root,), static=_join(root, "public"), locale=locale)


def _mkdocs(project: str, text: str | None) -> DocSite | None:
    docs_dir = _docs_dir(text or "")
    if docs_dir is None or _leaves(_join(project, docs_dir)):
        return None
    return DocSite("mkdocs", project, (_join(project, docs_dir),))


def _docs_dir(text: str) -> str | None:
    """Top-level `docs_dir` of `mkdocs.yml`: "docs" by default, None when unclear."""
    values = set()
    for match in _DOCS_DIR.finditer(text):
        raw = match[1].strip()
        if quoted := _QUOTED.fullmatch(raw):
            value = quoted[2]
            if not value:
                return None
        else:
            value = _COMMENT.sub("", raw).strip()
            if value and (value[0] in _YAML_INDICATORS or value[0] in "'\"" or ": " in value):
                return None
            value = value or "docs"
        values.add(value)
    if len(values) > 1:
        return None
    return values.pop() if values else "docs"
