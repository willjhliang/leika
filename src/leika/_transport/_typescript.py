"""Generate the browser's TypeScript message types from the Python dataclasses."""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
from collections import defaultdict
from types import UnionType
from typing import Any, Union

from typing_extensions import Literal, get_args, get_origin

from .._messages import MESSAGE_TYPES, _wire_fields

_RAW_TYPES = {
    bool: "boolean",
    float: "number",
    int: "number",
    str: "string",
    bytes: "Uint8Array<ArrayBuffer>",
    Any: "any",
    type(None): "null",
}


def _get_ts_type(typ: Any) -> str:
    origin = get_origin(typ)
    args = get_args(typ)
    if (origin is tuple and len(args) == 2 and args[1] is Ellipsis) or origin is list:
        return "(" + _get_ts_type(args[0]) + ")[]"
    if origin is tuple:
        return "[" + ", ".join(map(_get_ts_type, args)) + "]"
    if origin is dict:
        return "{[key: " + _get_ts_type(args[0]) + "]: " + _get_ts_type(args[1]) + "}"
    if origin is Literal:
        # JSON writes None, booleans, numbers and strings as TypeScript does.
        return " | ".join(map(json.dumps, args))
    if origin is Union or origin is UnionType:
        # A dictionary is an ordered set.
        return "(" + " | ".join({_get_ts_type(option): None for option in args}) + ")"
    if dataclasses.is_dataclass(typ):
        fields = (f"{json.dumps(name)}: {_get_ts_type(field)}" for name, field in _wire_fields(typ))
        return "{" + ", ".join(fields) + "}"
    if typ not in _RAW_TYPES:
        raise TypeError(f"Unsupported type annotation {typ!r}.")
    return _RAW_TYPES[typ]


def _union(name: str, members: list[str]) -> list[str]:
    return [
        f"export type {name} = ",
        *(f"  | {member}" for member in members[:-1]),
        f"  | {members[-1]};",
    ]


def generate_typescript_interfaces() -> str:
    """TypeScript interfaces for every wire message, their union and tag unions."""
    lines = [
        "// AUTOMATICALLY GENERATED message interfaces, from Python dataclass definitions.",
        "// This file should not be manually modified.",
    ]
    tags: defaultdict[str, list[str]] = defaultdict(list)
    for name, cls in MESSAGE_TYPES.items():
        if cls.__doc__ is not None:
            docstring = "\n * ".join(
                line.strip().replace("*/", "*\\/") for line in cls.__doc__.split("\n")
            )
            lines += [f"/** {docstring}", " *", " * (automatically generated)", " */"]
        for tag in cls._tags:
            tags[tag].append(name)
        lines += [f"export interface {name} {{", f'  type: "{name}";']
        lines += [
            f"  {json.dumps(field)}: {_get_ts_type(typ)};" for field, typ in _wire_fields(cls)
        ]
        lines.append("}")
    lines += ["", *_union("Message", list(MESSAGE_TYPES))]
    for tag, names in tags.items():
        lines += _union(tag, names)
    for tag, names in tags.items():
        lines += [
            f"const typeSet{tag} = new Set([" + ", ".join(map(json.dumps, names)) + "]);",
            f"export function is{tag}(message: Message): message is {tag} {{",
            f"    return typeSet{tag}.has(message.type);",
            "}",
        ]
    return "\n".join(lines) + "\n"


@functools.cache
def protocol_fingerprint() -> str:
    """A short hash of the package version and the generated TypeScript schema.

    The client offers it when connecting, so a page built from other code is
    turned away with a reason instead of misreading fields.
    """
    from .. import __version__

    source = f"{__version__}\n{generate_typescript_interfaces()}"
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:12]
