from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from leika._markdown import _link_markdown_assets
from leika._transport._http_assets import HttpAsset


@pytest.mark.parametrize(
    ("source", "expected", "destinations"),
    [
        ("![a](plot_(1).png)", "![a](/asset/1)", ["plot_(1).png"]),
        (r"![a](close\).png)", "![a](/asset/1)", ["close).png"]),
        ('![a](<with spaces.png> "title")', '![a](</asset/1> "title")', ["with spaces.png"]),
        ("![a](b.png 'title')", "![a](/asset/1 'title')", ["b.png"]),
        ("![a](http-chart.png)", "![a](/asset/1)", ["http-chart.png"]),
        ("![a ![b](c.png)](", "![a ![b](/asset/1)](", ["c.png"]),
        (
            "`![a](b.png)`\n```markdown\n![a](b.png)\n```\n![a](b.png)",
            "`![a](b.png)`\n```markdown\n![a](b.png)\n```\n![a](/asset/1)",
            ["b.png"],
        ),
        (
            "![a](b.png) ![c](c.png) ![d](b.png)",
            "![a](/asset/1) ![c](/asset/2) ![d](/asset/1)",
            ["b.png", "c.png"],
        ),
    ],
)
def test_markdown_links_each_relative_image_once_in_order(
    tmp_path: Path, source: str, expected: str, destinations: list[str]
) -> None:
    registered: list[Path] = []
    announced: list[tuple[str, str]] = []

    def register(path: Path) -> HttpAsset:
        registered.append(path)
        return HttpAsset(f"/asset/{len(registered)}", None)

    def on_asset(destination: str, url: str) -> None:
        announced.append((destination, url))

    linked = _link_markdown_assets(source, tmp_path, register, on_asset)

    assert linked == expected
    assert registered == [(tmp_path / name).resolve() for name in destinations]
    assert announced == [(name, f"/asset/{n}") for n, name in enumerate(destinations, 1)]


@pytest.mark.parametrize(
    "source",
    [
        "`![a](b.png)`",
        "`` ![a](`b.png) ``",
        "```markdown\n![a](b.png)\n```",
        "~~~\n![a](b.png)",
        r"\![a](b.png)",
        "![a](https://example.com/b.png)",
        "![a](mailto:b@example.com)",
        "![a](example+asset:value)",
        "![a](//example.com/b.png)",
        "![a](#figure)",
    ],
)
def test_markdown_leaves_code_escapes_and_uris_alone(tmp_path: Path, source: str) -> None:
    register = Mock()
    assert _link_markdown_assets(source, tmp_path, register) == source
    register.assert_not_called()


@pytest.mark.parametrize("reference", ["../figure.png", "../figure%2Epng", "absolute", "symlink"])
def test_markdown_assets_resolve_paths_outside_the_document_directory(
    tmp_path: Path, reference: str
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    figure = tmp_path / "figure.png"
    figure.write_bytes(b"image")
    if reference == "absolute":
        # A path-absolute URL, which on Windows keeps the document's drive.
        reference = "/" + figure.relative_to(figure.anchor).as_posix()
    elif reference == "symlink":
        docs.joinpath("linked.png").symlink_to(figure)
        reference = "linked.png"
    register = Mock(return_value=HttpAsset("/asset/figure", (4, 3)))

    linked = _link_markdown_assets(f"![figure]({reference})", docs, register)

    assert linked == "![figure](/asset/figure?w=4&h=3)"
    register.assert_called_once_with(figure.resolve())


@pytest.mark.parametrize("failure", [FileNotFoundError("missing"), ValueError("too large")])
def test_markdown_keeps_image_references_that_cannot_be_registered(
    tmp_path: Path, failure: Exception
) -> None:
    register = Mock(side_effect=failure)
    with pytest.warns(UserWarning, match="Failed to read image"):
        linked = _link_markdown_assets("![missing](../missing.png)", tmp_path, register)
    assert linked == "![missing](../missing.png)"
