"""The size a picture declares, read from its header alone.

A browser given an image's size before its bytes lays a document out once
instead of again as each figure lands.
"""

from __future__ import annotations

import struct

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_GIF_SIGNATURES = (b"GIF87a", b"GIF89a")

# Frame headers hold the precision, then the size. The gaps are DHT, JPG and DAC.
_JPEG_FRAME_MARKERS = frozenset(
    {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
)
# Markers with no length after them: start and end of image, and the restarts.
_JPEG_STANDALONE_MARKERS = frozenset({0x01, 0xD8, 0xD9}) | frozenset(range(0xD0, 0xD8))
# Start of scan: entropy-coded data follows, and a frame would have come first.
_JPEG_START_OF_SCAN = 0xDA


def image_pixel_size(data: bytes) -> tuple[int, int] | None:
    """The ``(width, height)`` a PNG, JPEG, GIF or WebP declares, or ``None``.

    ``None`` covers other formats, files truncated before their header ends,
    and SVG, which need not have a pixel size.
    """
    if data[:8] == _PNG_SIGNATURE and data[12:16] == b"IHDR":
        return _dimensions(">II", data[16:24])
    if data[:6] in _GIF_SIGNATURES:
        return _dimensions("<HH", data[6:10])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _webp_size(data)
    if data[:2] == b"\xff\xd8":
        return _jpeg_size(data)
    return None


def _dimensions(layout: str, chunk: bytes) -> tuple[int, int] | None:
    """Two packed integers as a size, if there are two and they are a size."""
    if len(chunk) != struct.calcsize(layout):
        return None
    width, height = struct.unpack(layout, chunk)
    if width <= 0 or height <= 0:
        return None
    return (width, height)


def _webp_size(data: bytes) -> tuple[int, int] | None:
    """The canvas size of an extended (VP8X), lossy (VP8) or lossless (VP8L) WebP."""
    if len(data) < 20:
        return None
    chunk_type = data[12:16]
    length = int.from_bytes(data[16:20], "little")
    if 20 + length > len(data):
        return None
    payload = data[20 : 20 + length]
    if chunk_type == b"VP8X":
        # Two 24-bit values, each the size minus one.
        if length != 10:
            return None
        return (
            int.from_bytes(payload[4:7], "little") + 1,
            int.from_bytes(payload[7:10], "little") + 1,
        )
    if chunk_type == b"VP8 ":
        if len(payload) < 10 or payload[3:6] != b"\x9d\x01\x2a":
            return None
        width = int.from_bytes(payload[6:8], "little") & 0x3FFF
        height = int.from_bytes(payload[8:10], "little") & 0x3FFF
        return (width, height) if width and height else None
    if chunk_type == b"VP8L":
        if len(payload) < 5 or payload[0] != 0x2F:
            return None
        packed = int.from_bytes(payload[1:5], "little")
        return ((packed & 0x3FFF) + 1, ((packed >> 14) & 0x3FFF) + 1)
    return None


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    """Step through JPEG's segments to its frame header, which may sit behind
    tens of kilobytes of EXIF or colour profile."""
    at = 2
    while at + 3 < len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        at += 2
        if marker == 0xFF:
            # A fill byte: the marker is whatever follows the last of them.
            at -= 1
            continue
        if marker in _JPEG_STANDALONE_MARKERS:
            continue
        if marker == _JPEG_START_OF_SCAN:
            return None
        length = int.from_bytes(data[at : at + 2], "big")
        if length < 2:
            return None
        if marker in _JPEG_FRAME_MARKERS:
            # [length][precision][height][width][component count][components];
            # a short segment must not borrow bytes from the next marker.
            if length < 11 or at + length > len(data):
                return None
            component_count = data[at + 7]
            if component_count == 0 or length != 8 + 3 * component_count:
                return None
            size = _dimensions(">HH", data[at + 3 : at + 7])
            return None if size is None else (size[1], size[0])
        at += length
    return None
