from __future__ import annotations

from pathlib import Path

from scripts import check_docs


def test_markdown_scanner_finds_links_and_python_blocks() -> None:
    text = r"""
[nested](guide_(draft).md "Guide")
[angle](<name with spaces.md> "Title")
[escaped](close\).md)
![image](image.png) <img src="logo&amp;mark.svg">

[reference]: reference.md "Reference title"

```text
[ignored](missing.md)
```
- item

  ```python
  with open("example") as stream:
      stream.read()
  ```
```bash
if then
```
"""
    targets, snippets = check_docs._markdown_blocks(text)

    assert sorted(targets) == [
        "close).md",
        "guide_(draft).md",
        "image.png",
        "logo&mark.svg",
        "name with spaces.md",
        "reference.md",
    ]
    assert snippets == ['with open("example") as stream:\n    stream.read()\n']


def test_repository_markdown_links_and_page_snippets_are_checked(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    content = root / "docs" / "content"
    content.mkdir(parents=True)
    (tmp_path / "outside.md").write_text("outside\n", encoding="utf-8")
    (root / "directory").mkdir()
    (root / "present.md").write_text("present\n", encoding="utf-8")
    (root / "README.md").write_text(
        "[fine](present.md)\n"
        "[escape](../outside.md)\n"
        "[directory](directory)\n"
        "[backslash](sub\\file.md)\n"
        "[windows](C:\\temp\\file.md)\n",
        encoding="utf-8",
    )
    # A page's links are the site build's to resolve, so only its code counts.
    (content / "page.md").write_text(
        "[api](leika.Server)\n```python\nif then\n```\n", encoding="utf-8"
    )

    sources, errors = check_docs._source_errors(root)

    assert {path.relative_to(root).as_posix() for path in sources} == {
        "README.md",
        "docs/content/page.md",
    }
    assert len(errors) == 5
    assert "README.md: absolute local target C:\\temp\\file.md" in errors
    assert "README.md: local target escapes repository: ../outside.md" in errors
    assert "README.md: missing regular file: directory" in errors
    assert "README.md: non-portable local target sub\\file.md" in errors
    assert any("page.md Python block 1" in error for error in errors)


def test_site_check_finds_broken_links_and_anchors(tmp_path: Path) -> None:
    site = tmp_path / "site"
    (site / "api").mkdir(parents=True)
    (site / "index.html").write_text(
        '<h2 id="top">Top</h2><a href="#top">self</a><a href="#gone">self</a>'
        '<a href="api/gui.html#leika.GuiApi">ok</a><a href="api/gui.html#leika.Nope">bad</a>'
        '<a href="missing.html">missing</a><img srcset="_static/a.png 2x">'
        '<a href="https://example.com/x">external</a>',
        encoding="utf-8",
    )
    (site / "api" / "gui.html").write_text(
        '<h2 id="leika.GuiApi">GuiApi</h2><a href="../index.html#top">home</a>', encoding="utf-8"
    )
    (site / "api" / "gui.md").write_text(
        f"[ok]({check_docs.SITE_URL}api/gui.md#leika.GuiApi)"
        f" [bad]({check_docs.SITE_URL}api/gui.md#nope)"
        f" [gone]({check_docs.SITE_URL}index.md)\n",
        encoding="utf-8",
    )
    (site / "404.html").write_text(
        '<base href="/leika/"><a href="index.html#top">home</a>', encoding="utf-8"
    )

    checked, errors, external = check_docs._site_errors(site)

    assert checked == 4
    assert sorted(errors) == [
        "api/gui.md: broken link index.md",
        "api/gui.md: no anchor #nope in api/gui.md#nope",
        "index.html: broken link _static/a.png",
        "index.html: broken link missing.html",
        "index.html: no anchor #gone",
        "index.html: no anchor #leika.Nope in api/gui.html#leika.Nope",
    ]
    assert external == {"https://example.com/x"}
