"""Shared runtime validation for public API values."""

from __future__ import annotations

import math
import re
from typing import cast


def validate_finite_number(value: object, name: str = "value") -> int | float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a number, not {type(value).__name__}.")
    number = cast(int | float, value)
    try:
        finite = math.isfinite(number)
    except OverflowError:  # An int too large for a float.
        finite = False
    if not finite:
        raise ValueError(f"{name} must be finite.")
    return number


def validate_positive_number(value: object, name: str) -> int | float:
    value = validate_finite_number(value, name)
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero.")
    return value


def validate_positive_integer(value: object, name: str) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")


def validate_nonnegative_integer(value: object, name: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")


_SURROGATE_PATTERN = re.compile("[\\ud800-\\udfff]")
_LAYOUT_ID_MAX_UTF16_CODE_UNITS = 1_024
_LAYOUT_ID_RESERVED = frozenset({"__proto__", "prototype", "constructor"})


def validate_layout_id(value: object, name: str) -> str:
    """Return one browser-persisted layout ID within the wire contract."""
    value = validate_unicode_string(value, name)
    if not value:
        raise ValueError(f"{name} must not be empty.")
    if value in _LAYOUT_ID_RESERVED:
        raise ValueError(f"{name} uses a reserved browser object identifier.")
    limit = _LAYOUT_ID_MAX_UTF16_CODE_UNITS
    # JavaScript measures strings in UTF-16 code units.
    if len(value) > limit or len(value.encode("utf-16-le")) // 2 > limit:
        raise ValueError(f"{name} must not exceed {limit} UTF-16 code units.")
    return value


def validate_unicode_string(value: object, name: str) -> str:
    """Return a string that is representable by the UTF-8 wire format."""
    if type(value) is not str:
        raise TypeError(f"{name} must be a string.")
    if not value.isascii() and _SURROGATE_PATTERN.search(value) is not None:
        raise ValueError(f"{name} must contain valid Unicode without surrogate code points.")
    return value


def validate_renderer_string(
    value: object,
    name: str,
    *,
    optional: bool = False,
) -> str | None:
    """Validate one string placed directly into browser-rendered UI."""
    if value is None and optional:
        return None
    if type(value) is not str:
        suffix = " or None" if optional else ""
        raise TypeError(f"{name} must be a string{suffix}.")
    return validate_unicode_string(value, name)
