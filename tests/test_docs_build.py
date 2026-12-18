from __future__ import annotations

from pathlib import Path

import pytest

from docs import apidoc, build

PACKAGE = '''
class Widget:
    """A widget.

    Call :meth:`spin` or :meth:`~Widget.stop`; ``Widget`` raises
    :class:`ValueError`. Example::

        widget.spin(2)

    .. attribute:: value
       :type: int

       The current value.
    """

    def __init__(self, size: int = 1, *, name: str) -> None:
        """Make one."""

    def spin(self, turns: int, /, *args: int, **kwargs: str) -> float:
        """Spin.

        Args:
            turns: How many.

        Returns:
            The angle.

        Raises:
            ValueError: If negative.
        """

    def stop(self) -> None:
        """Stop."""

    def _hidden(self) -> None:
        """Private."""

    def undocumented(self) -> None:
        pass


class Child(Widget):
    """A child."""


class Broken:
    """Names :meth:`missing`."""
'''


@pytest.fixture(scope="module")
def reference(tmp_path_factory: pytest.TempPathFactory) -> apidoc.Reference:
    src = tmp_path_factory.mktemp("src")
    (src / "toy").mkdir()
    (src / "toy" / "__init__.py").write_text(
        "from ._widget import Broken as Broken, Child as Child, Widget as Widget\n",
        encoding="utf-8",
    )
    (src / "toy" / "_widget.py").write_text(PACKAGE, encoding="utf-8")
    return apidoc.Reference(src, package="toy")


def test_class_reference_renders_signatures_members_and_markup(
    reference: apidoc.Reference,
) -> None:
    text = reference.render(apidoc.Directive.parse("::: toy.Widget"), 2)

    assert text.startswith("## `Widget` {#toy.Widget}\n\n```python\n")
    assert "class Widget(size: int = 1, *, name: str)" in text
    assert "Call [`spin()`](toy.Widget.spin) or [`stop()`](toy.Widget.stop)" in text
    assert (
        "`Widget` raises\n[`ValueError`](https://docs.python.org/3/library/exceptions.html#ValueError)"
        in text
    )
    assert "Example:\n\n```python\nwidget.spin(2)\n```" in text
    assert (
        "### `value` {#toy.Widget.value}\n\n```python\nvalue: int\n```\n\nThe current value."
        in text
    )
    assert "spin(turns: int, /, *args: int, **kwargs: str) -> float" in text
    assert "- `turns` (`int`): How many." in text
    assert "**Returns**\n\n- `float`: The angle." in text
    assert "**Raises**\n\n- `ValueError`: If negative." in text
    assert "_hidden" not in text and "undocumented" not in text


def test_directive_options_select_members(reference: apidoc.Reference) -> None:
    inherited = reference.render(apidoc.Directive.parse("::: toy.Child inherited exclude=stop"), 3)

    assert "#### `spin()` {#toy.Child.spin}" in inherited
    assert "toy.Child.stop" not in inherited
    with pytest.raises(ValueError, match="unresolved reference :meth:`missing`"):
        reference.render(apidoc.Directive.parse("::: toy.Broken"), 2)
    with pytest.raises(ValueError, match="unknown option"):
        apidoc.Directive.parse("::: toy.Widget members")
    with pytest.raises(ValueError, match="no such public object"):
        reference.render(apidoc.Directive.parse("::: toy.Nothing"), 2)


def test_front_matter_is_flat_and_requires_a_title_and_description() -> None:
    meta, body = build.front_matter("---\ntitle: A\ndescription: 'B: c'\n---\nBody\n", "page")

    assert meta == {"title": "A", "description": "B: c"}
    assert body == "Body\n"
    with pytest.raises(build.DocsError, match="needs description"):
        build.front_matter("---\ntitle: A\n---\n", "page")
    with pytest.raises(build.DocsError, match="is not one of"):
        build.front_matter("---\ntitle: A\nauthor: B\n---\n", "page")


def test_headings_take_explicit_ids_or_unique_slugs() -> None:
    tokens = build.markdown().parse(
        "## Bounds on `input`!\n\n## Bounds on input\n\n### `spin()` {#toy.Widget.spin}\n"
        "\n```python\n# not a heading\n```\n\n## Content\n"
    )
    headings = build.assign_heading_ids(tokens)

    assert [(h.level, h.id, h.text) for h in headings] == [
        (2, "bounds-on-input", "Bounds on input!"),
        (2, "bounds-on-input-1", "Bounds on input"),
        (3, "toy.Widget.spin", "spin()"),
        (2, "content-1", "Content"),  # The template's <main> is #content.
    ]


def _page(page_id: str, text: str) -> build.Page:
    file = build.CONTENT / f"{page_id}.md"
    page = build.Page(page_id, "Guides", page_id, "", page_id, file, file, text)
    page.headings = build.assign_heading_ids(build.markdown().parse(text))
    return page


def test_links_resolve_to_pages_anchors_api_entries_and_files() -> None:
    guide = _page("panes", "## Pages\n")
    api = _page("api/gui", "## `GuiApi` {#leika.GuiApi}\n")
    links = build.Links([guide, api])
    text = (
        "[a](api/gui.md#leika.GuiApi) [b](leika.GuiApi) [c](#pages) `[d](leika.Nope)`\n"
        '![e](../_static/leika.svg) [f](../../examples/custom_playback.py) <a href="leika.GuiApi">g</a>\n'
        "```\n[h](missing.md)\n```\n"
    )

    assert links.rewrite(guide, text, absolute=False) == (
        "[a](api/gui.html#leika.GuiApi) [b](api/gui.html#leika.GuiApi) [c](#pages)"
        " `[d](leika.Nope)`\n"
        "![e](_static/leika.svg)"
        f" [f]({build.REPOSITORY}/blob/main/examples/custom_playback.py)"
        ' <a href="api/gui.html#leika.GuiApi">g</a>\n'
        "```\n[h](missing.md)\n```\n"
    )
    assert links.rewrite(api, "[x](../panes.md#pages) [y](#leika.GuiApi)", absolute=True) == (
        f"[x]({build.SITE_URL}panes.md#pages) [y]({build.SITE_URL}api/gui.md#leika.GuiApi)"
    )
    assert links.errors == []

    links.rewrite(guide, "[x](leika.Nope) [y](api/gui.md#nope) [z](missing.md) [w](/abs.md)", False)
    assert links.errors == [
        "panes: no API entry for leika.Nope",
        "panes: api/gui.md#nope names no heading on api/gui",
        "panes: broken link missing.md",
        "panes: use a relative path, not /abs.md",
    ]


def test_quotes_marked_as_callouts_get_a_class_and_label() -> None:
    md = build.markdown()
    tokens = md.parse("> [!WARNING]\n> Mind the gap.\n")
    build.mark_callouts(tokens)
    rendered = md.renderer.render(tokens, md.options, {})

    assert rendered.startswith('<blockquote class="callout callout-warning">')
    assert '<strong class="callout-label">Warning</strong> Mind the gap.' in rendered


def test_pictures_with_clips_get_them_laid_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build, "STATIC", tmp_path)
    (tmp_path / "demo-light.mp4").touch()
    picture = (
        '<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="../_static/{0}-dark.png" />\n'
        '  <img src="../_static/{0}-light.png" alt="" />\n</picture>\n'
    )
    md = build.markdown()

    # Both themes' clips are needed.
    assert md.render(picture.format("demo")) == picture.format("demo")
    (tmp_path / "demo-dark.mp4").touch()
    assert md.render(picture.format("demo")) == (
        f'<div class="clip">{picture.format("demo").strip()}<video muted loop playsinline'
        ' preload="none" aria-hidden="true" data-light="../_static/demo-light.mp4"'
        ' data-dark="../_static/demo-dark.mp4"></video></div>\n'
    )


def test_static_sync_copies_changes_and_removes_stale_files(tmp_path: Path) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    (source / "sub").mkdir(parents=True)
    (source / "sub" / "a.png").write_bytes(b"a")
    (target).mkdir()
    (target / "stale.png").write_bytes(b"old")
    (target / "site.css").write_text("kept", encoding="utf-8")

    build._sync(source, target, keep={"site.css"})

    assert sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()) == [
        "site.css",
        "sub/a.png",
    ]


def test_whole_site_builds_with_agent_outputs(tmp_path: Path) -> None:
    built = build.build(out=tmp_path / "site")
    site = tmp_path / "site"

    assert [page.id for page in built.pages][:2] == ["index", "panes"]
    for page in built.pages:
        html = (site / page.html_path).read_text(encoding="utf-8")
        assert '<link rel="alternate" type="text/markdown" href="' in html
        assert (site / page.md_path).read_text(encoding="utf-8").startswith(f"# {page.title}\n")
    assert "api/gui.md" in (site / "llms.txt").read_text(encoding="utf-8")
    assert "#leika.GuiApi.add_slider" in (site / "search.json").read_text(encoding="utf-8")
    assert (site / "genindex.html").is_file() and (site / "404.html").is_file()
