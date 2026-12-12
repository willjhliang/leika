"""Argument checks and chunked sources for files sent to browsers."""

from __future__ import annotations

import codecs
import contextlib
import io
import mimetypes
import os
import unicodedata
from pathlib import Path
from typing import BinaryIO, Iterator

from ._transport._message_buffer import _FILE_TRANSFER_BUFFER_BYTES
from ._validation import validate_positive_integer

PREVIEW_MAX_BYTES = 64 * 1024 * 1024
"""Default size past which a preview is not sent. The browser still applies
lower renderer-specific limits (1 MiB Markdown and 16 MiB plain text)."""

MARKDOWN_RENDER_MAX_BYTES = 1024 * 1024
"""The bundled browser's Markdown render limit, which previews are measured against."""

PREVIEW_TEXT_LEAD_BYTES = 8192
_TEXT_EXTENSIONS = frozenset(
    ".md .markdown .cfg .conf .csv .diff .ini .log .lock .patch .properties "
    ".rst .tex .toml .tsv .txt .yaml .yml".split()
)
_TEXT_MIME_TYPES = frozenset(
    "application/javascript application/json application/x-ndjson application/x-sh "
    "application/xml application/yaml image/svg+xml".split()
)

_FILE_DISPLAY_NAME_MAX_CHARS = 255
_FILE_DISPLAY_NAME_MAX_UTF8_BYTES = 1024


def guess_mime_type(filename: str) -> str:
    """The MIME type a file is sent to the browser with, guessed from its name."""
    return mimetypes.guess_type(filename, strict=False)[0] or "application/octet-stream"


def is_markdown(filename: str) -> bool:
    """Whether the browser renders a file as Markdown, as its preview decides:
    by the name's extension or the MIME type guessed from it."""
    extension = Path(filename).suffix.lower()
    return extension in (".md", ".markdown") or guess_mime_type(filename) == "text/markdown"


def validate_file_display_name(filename: object) -> str:
    """Return a display basename or raise a clear argument error."""
    if type(filename) is not str:
        raise TypeError("filename must be a string")
    try:
        encoded = filename.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("filename must contain valid Unicode") from error
    if (
        not filename
        or not filename.strip()
        or len(filename) > _FILE_DISPLAY_NAME_MAX_CHARS
        or len(encoded) > _FILE_DISPLAY_NAME_MAX_UTF8_BYTES
        or filename in (".", "..")
        or "/" in filename
        or "\\" in filename
        or any(unicodedata.category(character).startswith("C") for character in filename)
    ):
        raise ValueError(
            "filename must be a non-empty display name of at most 255 characters, "
            "without path separators or control characters"
        )
    return filename


def validate_file_send(
    filename: str, content: bytes | Path, chunk_size: int
) -> tuple[str, bytes | Path]:
    """Check the arguments of one public file send."""
    filename = validate_file_display_name(filename)
    if type(content) is not bytes and not isinstance(content, Path):
        raise TypeError(
            "content must be bytes or a Path; a str is neither a file's contents"
            " (encode it) nor a path we would guess at (wrap it in Path)."
        )
    if type(chunk_size) is not int:
        raise TypeError("chunk_size must be an integer")
    validate_positive_integer(chunk_size, "chunk_size")
    # A part must fit the connection's file buffer, or it would wait forever.
    if chunk_size > _FILE_TRANSFER_BUFFER_BYTES:
        raise ValueError(f"chunk_size must be at most {_FILE_TRANSFER_BUFFER_BYTES} bytes (8 MiB).")
    return filename, content


def format_bytes(count: int) -> str:
    """A byte count for a person to read."""
    size = float(count)
    for unit in ("B", "KiB", "MiB"):
        if size < 1024.0:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} GiB"


def _read_parts(file: BinaryIO, size_bytes: int, chunk_size: int, path: Path) -> Iterator[bytes]:
    """Exactly ``size_bytes`` from an open file, ``chunk_size`` at a time."""
    for offset in range(0, size_bytes, chunk_size):
        expected = min(chunk_size, size_bytes - offset)
        part = file.read(expected)
        if len(part) != expected:
            # The browser waits for exactly the length announced.
            raise OSError(f"{path} shrank while it was being sent.")
        yield part


@contextlib.contextmanager
def file_parts(content: bytes | Path, chunk_size: int) -> Iterator[tuple[int, Iterator[bytes]]]:
    """The size of a file to send and its parts, from memory or from disk.

    The size comes from the open file, so a file replaced mid-send (a rotated
    log) is still sent whole.
    """
    if isinstance(content, bytes):
        yield (
            len(content),
            (content[i : i + chunk_size] for i in range(0, len(content), chunk_size)),
        )
        return
    with open(content, "rb") as file:
        size_bytes = os.fstat(file.fileno()).st_size
        yield size_bytes, _read_parts(file, size_bytes, chunk_size, content)


def iter_preview_text(
    filename: str, content: bytes | Path, max_bytes: int
) -> Iterator[tuple[str, int, int, str, bool]]:
    """Stream a text file as ``(mime, size, index, text, done)`` parts, read
    ahead of the file's own transfer: a small first part, then larger ones.

    Nothing for a file that is not text or is over ``max_bytes``, and only the
    first part of one over the browser's render limit.
    """
    mime = guess_mime_type(filename)
    extension = Path(filename).suffix.lower()
    if not (
        mime.startswith("text/")
        or mime in _TEXT_MIME_TYPES
        or mime.endswith(("+json", "+xml", "+yaml"))
        or extension in _TEXT_EXTENSIONS
    ):
        return
    render_limit = MARKDOWN_RENDER_MAX_BYTES if is_markdown(filename) else 16 * 1024 * 1024
    with open(content, "rb") if isinstance(content, Path) else io.BytesIO(content) as stream:
        size = len(content) if isinstance(content, bytes) else os.fstat(stream.fileno()).st_size
        if size > max_bytes:
            return
        target = PREVIEW_TEXT_LEAD_BYTES if size > render_limit else size
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        offset = index = 0
        while True:
            count = min(PREVIEW_TEXT_LEAD_BYTES if index == 0 else 32 * 1024, target - offset)
            data = stream.read(count)
            if len(data) != count:
                raise OSError(f"{filename} changed while its preview was being read")
            offset += count
            done = offset == target
            yield mime, size, index, decoder.decode(data, final=offset == size), done
            if done:
                return
            index += 1
