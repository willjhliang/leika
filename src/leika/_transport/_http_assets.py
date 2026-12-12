"""Immutable, content-addressed runtime HTTP assets."""

from __future__ import annotations

import gzip
import hashlib
import re
import threading
from pathlib import Path
from typing import NamedTuple

from ._image_headers import image_pixel_size

_HTTP_ASSET_URL_PREFIX = "/leika-assets/"
_HTTP_ASSET_MAX_BYTES = 64 * 1024 * 1024
"""Largest file one registration snapshots."""
_HTTP_ASSET_CACHE_MAX_BYTES = 128 * 1024 * 1024
"""Snapshot bytes retained before the oldest registrations are evicted; an
evicted URL answers 404, like one never registered."""


class HttpAsset(NamedTuple):
    """Where a registered file is served, and its size if it is a picture."""

    url: str
    """Root-relative URL path the file is served at; the client resolves it
    against the server's root, which may sit under a path prefix."""
    pixel_size: tuple[int, int] | None
    """``(width, height)`` if the file's header declares one, else ``None``."""


class Snapshot(NamedTuple):
    """A registered file's bytes, and a gzip copy of a pinned one."""

    content: bytes
    gzipped: bytes | None
    pinned: bool
    """Whether the file is the server's own code, the same for every app."""


class HttpAssetRegistry:
    """Snapshots of registered files, shared by every response.

    A file is served at ``/leika-assets/<sha256><suffix>``.
    """

    def __init__(self) -> None:
        self._snapshots: dict[str, bytes] = {}
        self._pinned: dict[str, Snapshot] = {}
        self._bytes = 0
        self._lock = threading.Lock()
        self._closed = False

    def close(self) -> None:
        """Release every snapshot and refuse later registrations."""
        with self._lock:
            self._closed = True
            self._snapshots.clear()
            self._pinned.clear()
            self._bytes = 0

    def get(self, name: str) -> Snapshot | None:
        with self._lock:
            pinned = self._pinned.get(name)
            if pinned is not None:
                return pinned
            content = self._snapshots.get(name)
            return None if content is None else Snapshot(content, None, False)

    def register(self, path: Path, *, pinned: bool = False) -> HttpAsset:
        """Snapshot a file under a URL named by its content hash, so responses
        can be cached forever. Raises ``OSError`` if the file cannot be read.

        A pinned file, the server's own such as Plotly's script, stays until
        shutdown outside the shared cache, gzipped for browsers that accept it."""
        if path.stat().st_size > _HTTP_ASSET_MAX_BYTES:
            raise ValueError(f"{path} is larger than the {_HTTP_ASSET_MAX_BYTES} byte limit")
        content = path.read_bytes()
        suffix = path.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,16}", suffix):
            suffix = ""
        name = hashlib.sha256(content).hexdigest() + suffix
        gzipped = gzip.compress(content, 6, mtime=0) if pinned else None
        with self._lock:
            if self._closed:
                raise RuntimeError("Cannot register HTTP assets after server shutdown.")
            if pinned:
                self._pinned[name] = Snapshot(content, gzipped, True)
            else:
                self._bytes -= len(self._snapshots.pop(name, b""))
                self._snapshots[name] = content
                self._bytes += len(content)
                while self._bytes > _HTTP_ASSET_CACHE_MAX_BYTES:
                    self._bytes -= len(self._snapshots.pop(next(iter(self._snapshots))))
        return HttpAsset(_HTTP_ASSET_URL_PREFIX + name, image_pixel_size(content))
