import pytest

from pyhyi.cli import main


def test_preview_apply_and_repeat(repo, capsys):
    repo.commit("docs: original", {"Old.md": "text\n", "docs/Guide.md": "guide\n"})
    repo.git("mv", "Old.md", "New name.md")
    repo.commit("docs: move")
    path = repo.write("README.md")
    original = (
        b'[link](Old.md?q=1#part "title") ![img](/docs/guide.md)\r\n'
        b'\r\n[ref]: <Old.md> "title"\r\n'
        b'<a href="Old.md">visit</a>\r\n'
        b"<!-- [example](Old.md) -->\r\n"
        b"`[literal](Old.md)` and [missing](unknown.md)\r\n"
    )
    path.write_bytes(original)
    args = ["fix", str(repo.root)]
    assert main([*args, "--dry-run"]) == 0
    assert "README.md:1: Old.md?q=1#part -> New%20name.md?q=1#part" in capsys.readouterr().out
    assert path.read_bytes() == original
    assert main(args) == 0
    assert path.read_bytes() == original.replace(b"Old.md?", b"New%20name.md?").replace(
        b"/docs/guide.md", b"/docs/Guide.md"
    ).replace(b"<Old.md>", b"<New%20name.md>").replace(b'href="Old.md"', b'href="New%20name.md"')
    assert main(args) == 0
    assert "0 link edit(s)" in capsys.readouterr().out


def test_fix_obeys_baseline_and_selection(repo):
    repo.commit("docs: link", {"Guide.md": "v", "README.md": "[guide](guide.md)\n"})
    args = ["fix", str(repo.root)]
    assert main(["baseline", str(repo.root)]) == 0
    assert main(args) == 0
    (repo.root / ".pyhyi-baseline.json").unlink()
    repo.write("pyhyi.toml", 'ignore = ["broken-doc-link"]\n')
    assert main(args) == 0
    assert (repo.root / "README.md").read_text() == "[guide](guide.md)\n"


def test_fix_only_new_occurrence_on_same_line(repo):
    path = repo.write("README.md", "[one](guide.md)\n")
    repo.commit("docs: guide", {"Guide.md": "v"})
    assert main(["baseline", str(repo.root)]) == 0
    path.write_text("[one](guide.md) [two](guide.md)\n")
    assert main(["fix", str(repo.root)]) == 0
    assert path.read_text() == "[one](guide.md) [two](Guide.md)\n"


def test_fix_preserves_local_replacement_of_moved_file(repo):
    repo.commit("docs: guide", {"guide.md": "v", "README.md": "[one](guide.md)"})
    repo.git("mv", "guide.md", "moved.md")
    repo.commit("docs: move")
    repo.write("guide.md", "local draft")
    assert main(["fix", str(repo.root)]) == 0
    assert (repo.root / "README.md").read_text() == "[one](guide.md)"


def test_multiple_historical_destinations_are_left_alone(repo):
    repo.commit("docs: first", {"old.md": "one", "README.md": "[x](old.md)"})
    repo.git("mv", "old.md", "one.md")
    repo.commit("docs: move first")
    repo.commit("docs: second", {"old.md": "two"})
    repo.git("mv", "old.md", "two.md")
    repo.commit("docs: move second")
    assert main(["fix", str(repo.root)]) == 0
    assert (repo.root / "README.md").read_text() == "[x](old.md)"


def test_fix_leaves_site_links_alone(repo, capsys):
    repo.commit(
        "docs: site",
        {
            "site/.vitepress/config.ts": "export default {}\n",
            "site/guide/Setup.md": "",
            "site/guide/intro.md": "[a](/guide/Setup) [b](./Setup) [c](setup.md)\n",
        },
    )
    assert main(["fix", str(repo.root)]) == 0
    assert "site/guide/intro.md:1: setup.md -> Setup.md" in capsys.readouterr().out
    text = (repo.root / "site/guide/intro.md").read_text()
    assert text == "[a](/guide/Setup) [b](./Setup) [c](Setup.md)\n"


@pytest.mark.parametrize("reused", ["source", "destination", "middle"])
def test_fix_rejects_reused_paths(repo, capsys, reused):
    link = "[Guide](guide.md)\n"
    repo.commit("docs: guide", {"guide.md": "API v1\n", "README.md": link})
    repo.git("mv", "guide.md", "old.md")
    repo.commit("docs: move")
    if reused == "source":
        repo.commit("docs: publish v2", {"guide.md": "API v2\n", "README.md": "[v2](guide.md)\n"})
        link = "[v2](guide.md)\n"
        repo.git("rm", "guide.md")
        repo.commit("docs: retire v2")
    else:
        repo.git("rm", "old.md")
        repo.commit("docs: retire v1")
        repo.commit("docs: unrelated notes", {"old.md": "Meeting minutes\n"})
        if reused == "middle":
            repo.git("mv", "old.md", "minutes.md")
            repo.commit("docs: move minutes")

    assert main(["check", str(repo.root), "--select", "broken-doc-link"]) == 1
    assert "hint:" not in capsys.readouterr().out
    for flags in (["--dry-run"], []):
        assert main(["fix", str(repo.root), *flags]) == 0
        assert "0 link edit(s)" in capsys.readouterr().out
        assert (repo.root / "README.md").read_text() == link


def test_fix_follows_a_unique_chain(repo):
    repo.commit("docs: guide", {"a.md": "API\n", "README.md": "[Guide](a.md)\n"})
    for old, new in (("a.md", "b.md"), ("b.md", "c.md")):
        repo.git("mv", old, new)
        repo.commit("docs: move")
    assert main(["fix", str(repo.root)]) == 0
    assert (repo.root / "README.md").read_text() == "[Guide](c.md)\n"
