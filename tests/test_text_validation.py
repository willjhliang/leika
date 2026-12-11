from __future__ import annotations

import pytest

from leika._validation import validate_layout_id, validate_unicode_string


def test_layout_ids_are_measured_in_utf16_code_units() -> None:
    assert validate_layout_id("😀" * 512, "id") == "😀" * 512
    with pytest.raises(ValueError, match="1024 UTF-16"):
        validate_layout_id("😀" * 512 + "x", "id")


@pytest.mark.parametrize("text", ["abc\ud800", "😀\udfffxyz"])
def test_unicode_validation_rejects_surrogates(text: str) -> None:
    with pytest.raises(ValueError, match="surrogate"):
        validate_unicode_string(text, "text")
