from __future__ import annotations

from pathlib import Path

from scripts import check_docs


def test_markdown_scanner_finds_links_includes_and_python_blocks() -> None:
    text = r"""
[nested](guide_(draft).md "Guide")
[angle](<name with spaces.md> "Title")
[escaped](close\).md)
![image](image.png) <img src="logo&amp;mark.svg">

[reference]: reference.md "Reference title"

```text
[ignored](missing.md)
```
```{include} included.md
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
        "included.md",
        "logo&mark.svg",
        "name with spaces.md",
        "reference.md",
    ]
    assert snippets == ['with open("example") as stream:\n    stream.read()\n']


def test_recursive_markdown_and_rst_links_are_checked_and_contained(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    nested = root / "docs" / "nested"
    nested.mkdir(parents=True)
    (root / "README.md").write_text("[docs](docs/nested/page.md)\n", encoding="utf-8")
    (nested / "asset.txt").write_text("asset\n", encoding="utf-8")
    (nested / "image.png").write_bytes(b"image")
    (nested / "page.md").write_text(
        "[asset](asset.txt)\n![image](image.png)\n",
        encoding="utf-8",
    )
    (nested / "references.rst").write_text(
        ".. include:: asset.txt\n"
        ".. image:: image.png\n"
        "`asset <asset.txt>`_\n"
        ":download:`asset <asset.txt>`\n",
        encoding="utf-8",
    )

    sources, errors = check_docs._documentation_errors(root)

    assert {path.relative_to(root).as_posix() for path in sources} == {
        "README.md",
        "docs/nested/page.md",
        "docs/nested/references.rst",
    }
    assert errors == []


def test_check_rejects_escapes_directories_nonportable_targets_and_bad_python(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    docs = root / "docs"
    docs.mkdir(parents=True)
    (tmp_path / "outside.md").write_text("outside\n", encoding="utf-8")
    (docs / "directory").mkdir()
    (docs / "bad.md").write_text(
        "[escape](../../outside.md)\n"
        "[directory](directory)\n"
        "[backslash](sub\\file.md)\n"
        "[windows](C:\\temp\\file.md)\n"
        "```python\nif then\n```\n",
        encoding="utf-8",
    )

    _, errors = check_docs._documentation_errors(root)

    assert any("escapes repository" in error for error in errors)
    assert any("missing regular file: directory" in error for error in errors)
    assert any("non-portable local target sub\\file.md" in error for error in errors)
    assert any("absolute local target C:\\temp\\file.md" in error for error in errors)
    assert any("bad.md Python block 1" in error for error in errors)
