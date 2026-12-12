"""Shared runtime validation for public API values."""

from __future__ import annotations

import math
from typing import cast


def validate_bool(value: object, name: str) -> bool:
    """Return a bool, exactly; 0 and 1 are not flags."""
    if type(value) is not bool:
        raise TypeError(f"{name} must be a bool, not {type(value).__name__}.")
    return cast(bool, value)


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


_LAYOUT_ID_MAX_UTF16_CODE_UNITS = 1_024
_LAYOUT_ID_RESERVED = frozenset({"__proto__", "prototype", "constructor"})


def validate_layout_id(value: object, name: str) -> str:
    """Return one browser-persisted layout ID within the wire contract."""
    value = validate_string(value, name)
    if not value:
        raise ValueError(f"{name} must not be empty.")
    if value in _LAYOUT_ID_RESERVED:
        raise ValueError(f"{name} uses a reserved browser object identifier.")
    limit = _LAYOUT_ID_MAX_UTF16_CODE_UNITS
    # JavaScript measures strings in UTF-16 code units. Encoding also refuses
    # a lone surrogate, which no browser string can hold.
    if len(value) > limit or len(value.encode("utf-16-le")) // 2 > limit:
        raise ValueError(f"{name} must not exceed {limit} UTF-16 code units.")
    return value


def validate_string(value: object, name: str) -> str:
    """Return a string, exactly; a str subclass could encode differently.
    Queueing a message refuses one with a lone surrogate, which UTF-8 cannot
    carry, before anything changes."""
    if type(value) is not str:
        raise TypeError(f"{name} must be a string.")
    return value
