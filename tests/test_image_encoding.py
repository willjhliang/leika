from __future__ import annotations

import warnings
import zlib
from io import BytesIO
from typing import Any, cast

import numpy as np
import pytest
from PIL import Image

from leika._image_encoding import prepare_image


def test_rgb_and_rgba_auto_formats() -> None:
    rgb = np.zeros((4, 5, 3), dtype=np.uint8)
    rgba = np.zeros((4, 5, 4), dtype=np.uint8)
    _, rgb_format, rgb_bytes = prepare_image(rgb, "auto", 90)
    _, rgba_format, rgba_bytes = prepare_image(rgba, "auto", None)
    assert rgb_format == "jpeg"
    assert rgb_bytes.startswith(b"\xff\xd8")
    assert rgba_format == "png"
    assert rgba_bytes.startswith(b"\x89PNG")


def test_prepared_snapshot_is_private_and_keeps_the_source_dtype() -> None:
    image = np.linspace(0.0, 1.0, 60, dtype=np.float32).reshape(4, 5, 3)
    snapshot, image_format, payload = prepare_image(image, "png", None)
    assert image_format == "png" and payload
    assert snapshot.dtype == np.float32
    assert not np.shares_memory(snapshot, image)
    np.testing.assert_array_equal(snapshot, image)


def test_jpeg_drops_rgba_alpha_with_a_warning() -> None:
    with pytest.warns(UserWarning, match="alpha"):
        _, image_format, payload = prepare_image(np.zeros((2, 3, 4), np.uint8), "jpeg", None)
    assert image_format == "jpeg"
    with Image.open(BytesIO(payload)) as decoded:
        assert decoded.mode == "RGB" and decoded.size == (3, 2)


@pytest.mark.parametrize(
    "shape", [(4, 5), (4, 5, 1), (4, 5, 2), (4, 5, 5), (4,), (0, 5, 3), (5, 0, 4)]
)
def test_invalid_shapes_raise(shape: tuple[int, ...]) -> None:
    image = np.zeros(shape, dtype=np.uint8)
    with pytest.raises(ValueError, match="height, width"):
        prepare_image(image, "png", None)


def test_non_numeric_images_raise() -> None:
    with pytest.raises(TypeError, match="numpy array"):
        prepare_image(cast(Any, [[[0, 0, 0]]]), "png", None)
    with pytest.raises(TypeError, match="integer or floating"):
        prepare_image(np.zeros((1, 1, 3), dtype=bool), "png", None)


def test_extreme_float16_image_values_saturate_without_overflow_warning() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        _, _, payload = prepare_image(
            np.array([[[np.finfo(np.float16).max, 0.5, -100.0]]], dtype=np.float16),
            "png",
            None,
        )
    assert payload


@pytest.mark.parametrize("dtype", [np.float16, np.float32, np.float64])
def test_float_normalization_preserves_values_and_caller_storage(dtype: Any) -> None:
    from leika._image_encoding import colors_to_uint8

    source = np.linspace(-0.5, 1.5, 120, dtype=dtype).reshape(5, 8, 3)
    before = source.copy()
    # Include strided callers: clipping must own the destination before scaling.
    view = source[:, ::2, :]
    expected = (np.clip(view, 0, 1) * 255.0).astype(np.uint8)
    result = colors_to_uint8(view)
    np.testing.assert_array_equal(result, expected)
    np.testing.assert_array_equal(source, before)
    assert not np.shares_memory(result, source)


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_float_normalization_spans_blocks_and_refuses_any_non_finite_value(bad: float) -> None:
    from leika._image_encoding import _FLOAT_BLOCK, colors_to_uint8

    source = np.linspace(-0.5, 1.5, 3 * (2 * _FLOAT_BLOCK + 7), dtype=np.float64).reshape(-1, 1, 3)
    expected = (np.clip(source, 0, 1) * 255.0).astype(np.uint8)
    np.testing.assert_array_equal(colors_to_uint8(source), expected)
    source[-1, 0, 2] = bad
    with pytest.raises(ValueError, match="finite"):
        colors_to_uint8(source)


# The last two span several deflate strips, the very last ending on a strip's edge.
@pytest.mark.parametrize(
    "shape",
    [(1, 1, 3), (1, 7, 4), (9, 1, 3), (31, 17, 4), (64, 48, 3), (300, 400, 4), (131072, 1, 3)],
)
def test_png_decodes_to_the_exact_pixels(shape: tuple[int, int, int]) -> None:
    pixels = np.random.default_rng(sum(shape)).integers(0, 256, shape, dtype=np.uint8)
    _, image_format, payload = prepare_image(pixels, "png", None)
    assert image_format == "png"
    with Image.open(BytesIO(payload)) as decoded:
        assert decoded.mode == ("RGBA" if shape[2] == 4 else "RGB")
        np.testing.assert_array_equal(np.asarray(decoded), pixels)
    at, tags = 8, []
    while at < len(payload):
        length = int.from_bytes(payload[at : at + 4], "big")
        chunk = payload[at + 4 : at + 8 + length]
        assert payload[at + 8 + length : at + 12 + length] == zlib.crc32(chunk).to_bytes(4, "big")
        tags.append(chunk[:4])
        at += 12 + length
    assert tags == [b"IHDR", b"IDAT", b"IEND"]
