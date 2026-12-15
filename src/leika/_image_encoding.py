"""Image preparation shared by GUI images and image panes."""

from __future__ import annotations

import os
import struct
import warnings
import zlib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from typing import Literal

import numpy as np
import numpy.typing as npt

_FLOAT_BLOCK = 1 << 16
"""Float values converted at a time, so a block stays in cache through its passes."""


def colors_to_uint8(colors: np.ndarray) -> npt.NDArray[np.uint8]:
    """Convert intensities to uint8: floats are read as [0, 1] and integers as
    [0, 255], saturating outside those ranges. Accepts any shape."""
    if colors.dtype == np.uint8:
        return colors
    if np.issubdtype(colors.dtype, np.floating):
        values = colors.reshape(-1)
        result = np.empty(values.size, np.uint8)
        scaled = np.empty(min(values.size, _FLOAT_BLOCK), colors.dtype)
        for start in range(0, values.size, _FLOAT_BLOCK):
            block = values[start : start + _FLOAT_BLOCK]
            if not np.isfinite(block).all():
                raise ValueError("Image values must be finite.")
            part = scaled[: block.size]
            # Clip before scaling, so a large finite float16 saturates rather
            # than overflowing during the multiplication.
            np.clip(block, 0, 1, out=part)
            np.multiply(part, 255.0, out=part)
            result[start : start + block.size] = part
        return result.reshape(colors.shape)
    if np.issubdtype(colors.dtype, np.integer):
        return np.clip(colors, 0, 255).astype(np.uint8)
    raise TypeError("Image values must use an integer or floating dtype.")


def prepare_image(
    image: np.ndarray,
    format: Literal["auto", "png", "jpeg"],
    jpeg_quality: int | None,
) -> tuple[np.ndarray, Literal["jpeg", "png"], bytes]:
    """Copy an RGB or RGBA array and encode it for the browser, returning the
    copy, the resolved format and its bytes. "auto" picks PNG for RGBA and JPEG
    for RGB; JPEG quality defaults to 85."""
    if type(format) is not str or format not in ("auto", "png", "jpeg"):
        raise ValueError(f"format must be 'auto', 'png', or 'jpeg'; got {format!r}.")
    if jpeg_quality is not None and (type(jpeg_quality) is not int or not 0 <= jpeg_quality <= 100):
        raise ValueError("jpeg_quality must be an integer from 0 to 100.")
    if not isinstance(image, np.ndarray):
        raise TypeError("image must be a numpy array.")
    if image.ndim != 3 or image.shape[2] not in (3, 4) or 0 in image.shape:
        raise ValueError(
            "image must have positive height and width and shape (height, width, 3) "
            "for RGB or (height, width, 4) for RGBA."
        )
    if image.dtype.kind not in "iuf":
        raise TypeError("image must have an integer or floating dtype.")
    snapshot = image.copy()
    alpha = snapshot.shape[2] == 4
    resolved: Literal["jpeg", "png"] = ("png" if alpha else "jpeg") if format == "auto" else format
    pixels = colors_to_uint8(snapshot)
    if resolved == "png":
        return snapshot, resolved, _png(pixels)
    if alpha:
        warnings.warn("Encoding an RGBA image as JPEG discards its alpha channel.", stacklevel=3)
    # Imported here: Pillow costs tens of milliseconds, and PNG needs none of it.
    from PIL import Image

    output = BytesIO()
    quality = 85 if jpeg_quality is None else jpeg_quality
    Image.fromarray(pixels[..., :3]).save(output, format="JPEG", quality=quality)
    return snapshot, resolved, output.getvalue()


_PNG_CHUNK_BYTES = 1 << 30
"""The most image data in one chunk, under the format's limit of 2**31 - 1."""


def _png(pixels: npt.NDArray[np.uint8]) -> bytes:
    """Encode RGB or RGBA pixels as PNG, for speed: each row stored as its
    difference from the row above (PNG's "Up" filter), deflated at zlib's
    fastest level in parallel strips. Pillow picks a filter per row by trying
    several, which costs as much as the compression and seldom makes a
    smaller file."""
    height, width, channels = pixels.shape
    rows = pixels.reshape(height, width * channels)
    filtered = np.empty((height, width * channels + 1), np.uint8)
    filtered[:, 0] = 2  # Up; above the first row is a row of zeros.
    filtered[0, 1:] = rows[0]
    np.subtract(rows[1:], rows[:-1], out=filtered[1:, 1:])
    data = _deflate(memoryview(filtered.reshape(-1)))
    header = struct.pack(">IIBBBBB", width, height, 8, 6 if channels == 4 else 2, 0, 0, 0)
    chunks = [
        (b"IHDR", header),
        *(
            (b"IDAT", data[at : at + _PNG_CHUNK_BYTES])
            for at in range(0, len(data), _PNG_CHUNK_BYTES)
        ),
        (b"IEND", b""),
    ]
    parts = [b"\x89PNG\r\n\x1a\n"]
    for tag, body in chunks:
        parts += (
            struct.pack(">I", len(body)),
            tag,
            body,
            struct.pack(">I", zlib.crc32(body, zlib.crc32(tag))),
        )
    return b"".join(parts)


_STRIP_BYTES = 1 << 18
"""Bytes deflated per task: small enough to spread a 512x512 image over
threads, large enough that a strip's fresh window costs under 1% in size."""

_deflaters: tuple[int, ThreadPoolExecutor] | None = None
"""This process's deflate threads, made on first use; a forked child makes its own."""


def _deflate(data: memoryview) -> bytes:
    """``zlib.compress(data, 1)``, compressed in strips on up to eight threads,
    as pigz does: each strip but the last ends at a byte boundary with a sync
    flush, so the raw strips join into one deflate stream. zlib frees the GIL
    while it compresses, so the strips run in parallel."""
    global _deflaters
    if _deflaters is None or _deflaters[0] != os.getpid():
        pool = ThreadPoolExecutor(min(8, os.cpu_count() or 1), "leika-deflate")
        _deflaters = os.getpid(), pool
    pool = _deflaters[1]

    def strip(at: int) -> bytes:
        end = at + _STRIP_BYTES
        compressor = zlib.compressobj(1, zlib.DEFLATED, -zlib.MAX_WBITS)
        last = end >= len(data)
        return compressor.compress(data[at:end]) + compressor.flush(
            zlib.Z_FINISH if last else zlib.Z_SYNC_FLUSH
        )

    checksum = pool.submit(zlib.adler32, data)
    strips = pool.map(strip, range(0, len(data), _STRIP_BYTES))
    # The zlib header: deflate with a 32 KiB window, at the fastest level.
    return b"".join([b"\x78\x01", *strips, checksum.result().to_bytes(4, "big")])
