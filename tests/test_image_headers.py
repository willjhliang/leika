from __future__ import annotations

import io
import struct
import zlib

import numpy as np
import pytest
from PIL import Image

from leika._image_encoding import prepare_image
from leika._transport._image_headers import image_pixel_size


def _png(width: int, height: int) -> bytes:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(tag + payload))
        return struct.pack(">I", len(payload)) + tag + payload + crc

    rows = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def _gif(width: int, height: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00" * 7


def _webp(lossless: bool) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (23, 45)).save(buffer, format="WEBP", lossless=lossless)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("data", "size"),
    [
        (_png(640, 360), (640, 360)),
        (_gif(12, 34), (12, 34)),
        (_webp(lossless=True), (23, 45)),
        (_webp(lossless=False), (23, 45)),
    ],
)
def test_headers_declare_their_size(data: bytes, size: tuple[int, int]) -> None:
    assert image_pixel_size(data) == size


@pytest.mark.parametrize("encoding", ["png", "jpeg"])
@pytest.mark.parametrize("shape", [(360, 640), (1, 1), (17, 3)])
def test_leikas_own_encodings_round_trip_their_shape(encoding: str, shape: tuple) -> None:
    height, width = shape
    _, _, data = prepare_image(np.zeros((height, width, 3), dtype=np.uint8), encoding, None)  # type: ignore[arg-type]
    assert image_pixel_size(data) == (width, height)


def test_a_jpeg_is_found_behind_its_metadata() -> None:
    _, _, data = prepare_image(np.zeros((8, 16, 3), dtype=np.uint8), "jpeg", None)
    padding = b"\xff\xe1" + struct.pack(">H", 40_002) + b"\x00" * 40_000
    assert image_pixel_size(data[:2] + padding + data[2:]) == (16, 8)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x89PNG\r\n\x1a\n",  # A signature and nothing after it.
        _png(4, 4)[:20],  # Truncated mid-header.
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",  # No pixel size to give.
        b"\xff\xd8\xff\xd9",  # A JPEG that ends before any frame.
        b"RIFF\x00\x00\x00\x00WEBPVP8 ",  # A WebP header with no payload.
        _gif(0, 10),  # A zero dimension is not a size.
        b"not an image at all",
    ],
)
def test_what_cannot_be_read_is_none_rather_than_a_guess(data: bytes) -> None:
    assert image_pixel_size(data) is None
