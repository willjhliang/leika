"""Markdown image rewriting: local images become registered HTTP assets."""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

if TYPE_CHECKING:
    from ._transport._http_assets import HttpAsset

_ESCAPE = re.compile(r"\\([\\`*_[\]{}()#+\-.!<> ])")
_FENCE = re.compile(r"[ \t]{0,3}([`~]{3,})(.*)")
# A backtick run, or an image opener after an even number of backslashes.
_TOKEN = re.compile(r"(`+)|(?<!\\)(?:\\\\)*!\[")
_NESTING = re.compile(r"\\.|[][()]|\s", re.S)
_OPENING = re.compile(r"\(\s*")
_ANGLE = re.compile(r"<((?:\\.|[^\\>\r\n])*)>", re.S)
_TITLE_AND_CLOSE = re.compile(r"""\s*(?:"(?:\\.|[^\\"])*"\s*|'(?:\\.|[^\\'])*'\s*)?\)""", re.S)


def _blank_fences(markdown: str) -> str:
    """Blank out fenced code blocks, keeping offsets; an unclosed fence runs to the end."""
    lines = markdown.splitlines(keepends=True)
    fence = ""
    for number, line in enumerate(lines):
        match = _FENCE.match(line)
        marker, rest = match.groups() if match else ("", "")
        if fence:
            if marker[:1] == fence[0] and len(marker) >= len(fence) and not rest.strip():
                fence = ""
        elif marker:
            fence = marker
        else:
            continue
        lines[number] = " " * len(line)
    return "".join(lines)


def _unnested_end(text: str, start: int, brackets: str) -> int:
    """Return where ``text[start:]`` reaches an unnested closing bracket, or ``len(text)``.

    Backslash escapes are skipped, and a ``"()"`` destination also ends at whitespace.
    """
    opener, closer = brackets
    depth = 0
    for token in _NESTING.finditer(text, start):
        if token[0] == opener:
            depth += 1
        elif depth == 0 and (token[0] == closer or (brackets == "()" and token[0].isspace())):
            return token.start()
        elif token[0] == closer:
            depth -= 1
    return len(text)


def _image_destinations(markdown: str) -> Iterator[tuple[int, int, str]]:
    """Yield ``(start, end, unescaped destination)`` for each inline image outside code."""
    unfenced = _blank_fences(markdown)
    index = 0
    # Only a code span or image has to start outside a fence; either may run into one.
    while token := _TOKEN.search(unfenced, index):
        index = token.end()
        if token[1]:
            closing = re.compile(f"(?<!`){token[1]}(?!`)").search(markdown, index)
            if closing:
                index = closing.end()
            continue
        opening = _OPENING.match(markdown, _unnested_end(markdown, index, "[]") + 1)
        if opening is None:
            continue
        start = opening.end()
        if markdown.startswith("<", start):
            angle = _ANGLE.match(markdown, start)
            if angle is None:
                continue
            (start, end), after = angle.span(1), angle.end()
        else:
            end = after = _unnested_end(markdown, start, "()")
        if tail := _TITLE_AND_CLOSE.match(markdown, after):
            index = tail.end()
            yield start, end, _ESCAPE.sub(r"\1", markdown[start:end])


def _relative_path(url: str) -> str | None:
    """Return the file path of a true relative URL; ``None`` for every URI form."""
    if url.startswith(("#", "//")):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or not parts.path:
            return None
        return unquote(parts.path, errors="strict")
    except ValueError:  # Also an invalid percent-encoding.
        return None


def _link_markdown_assets(
    markdown: str,
    image_root: Path,
    register: Callable[[Path], HttpAsset],
    on_asset: Callable[[str, str], None] | None = None,
) -> str:
    """Point a document's relative images at server URLs of their own.

    URLs, fragments and every URI scheme pass through untouched, as does a
    local image that cannot be read, which then renders broken as it would
    anywhere else. ``on_asset`` receives each unique resolved destination as
    soon as it is registered, in document order.
    """
    linked: dict[str, str] = {}
    pieces: list[str] = []
    cursor = 0
    for start, end, url in _image_destinations(markdown):
        if url not in linked:
            path = _relative_path(url)
            if path is None:
                continue
            try:
                asset = register((image_root / path).resolve())
            except (OSError, ValueError):
                warnings.warn(
                    f"Failed to read image {url}, relative to {image_root}.", stacklevel=2
                )
                continue
            linked[url] = asset.url
            if asset.pixel_size is not None:
                linked[url] += "?w={}&h={}".format(*asset.pixel_size)
            if on_asset is not None:
                on_asset(url, linked[url])
        pieces += markdown[cursor:start], linked[url]
        cursor = end
    return "".join(pieces) + markdown[cursor:]
