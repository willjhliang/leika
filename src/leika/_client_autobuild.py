"""Build the browser client when its sources no longer match the last build.

An installed wheel ships the build without sources, so it never builds. This
imports only the standard library, so the Hatch build hook can load it from a
bare source tree.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

client_dir = Path(__file__).resolve().parent / "client"
build_dir = client_dir / "build"
BUILD_OUTPUTS = ("index.html", "assets", "THIRD_PARTY_NOTICES.txt")
"""The page, the scripts, stylesheet and fonts it loads, named by their content, and
the notices."""

_source_stamp = build_dir / ".leika-sources"
"""The hash of the sources the build was made from, then the signature of their
sizes and modification times that last matched it, if any."""
_SETTLED_NS = 10_000_000_000
"""How long a source must be unmodified before its stats vouch for its content: a
modification time can be as coarse as a second on some filesystems, so a file edited in the
second it was checked can keep its size and time."""
_install_stamp = client_dir / "node_modules" / ".leika-install"
_lock_path = build_dir / ".leika-build.lock"


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _sources() -> list[Path]:
    """Every file a build reads: the client tree minus `build`, `node_modules` and
    hidden directories, in a fixed order."""
    sources = []
    for root, directories, names in os.walk(client_dir):
        if root == str(client_dir):
            directories[:] = [
                name
                for name in directories
                if name not in ("build", "node_modules") and not name.startswith(".")
            ]
        directories.sort()
        sources += [Path(root, name) for name in sorted(names)]
    return sources


def _source_hash(sources: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.relative_to(client_dir).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _stat_signature(sources: list[Path]) -> str | None:
    """A hash of each source's name, size and modification time, or None while
    a source is too recently modified to vouch for its content."""
    digest = hashlib.sha256()
    settled = time.time_ns() - _SETTLED_NS
    for path in sources:
        metadata = path.stat()
        if metadata.st_mtime_ns > settled:
            return None
        name = path.relative_to(client_dir).as_posix()
        digest.update(f"{name}\0{metadata.st_size}\0{metadata.st_mtime_ns}\0".encode())
    return digest.hexdigest()


def _write_stamp(source_hash: str, signature: str | None) -> None:
    """Replace the stamp whole, so a concurrent check never reads half of it."""
    staging = _source_stamp.with_name(f"{_source_stamp.name}.{os.getpid()}")
    staging.write_text(f"{source_hash}\n{signature or ''}", encoding="utf-8")
    os.replace(staging, _source_stamp)


def is_current() -> bool:
    """Whether `build/` holds every output, built from the sources beside it. The
    sources are read only when their sizes or modification times changed since
    the last check that matched them."""
    if not all((build_dir / name).exists() for name in BUILD_OUTPUTS):
        return False
    stamp = (_read(_source_stamp) or "").split("\n")
    sources = _sources()
    signature = _stat_signature(sources)
    if signature is not None and stamp[1:] == [signature]:
        return True
    if stamp[0] != _source_hash(sources):
        return False
    if signature is not None:
        # Only a shortcut for the next check: a read-only build may skip it.
        with contextlib.suppress(OSError):
            _write_stamp(stamp[0], signature)
    return True


@contextlib.contextmanager
def _build_lock() -> Iterator[None]:
    """Serialize builds across processes, such as parallel test workers."""
    build_dir.mkdir(exist_ok=True)
    with open(_lock_path, "w") as lock:
        if os.name == "posix":
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def build_client() -> None:
    """Build the client into `build/` unless it already matches its sources."""
    npm = shutil.which("npm")
    if npm is None:
        raise RuntimeError(
            "Building the Leika client needs npm on PATH. Install Node.js 24 "
            "(see docs/content/development.md) and retry."
        )
    with _build_lock():
        # Re-checked under the lock: whoever held it may have just built this.
        if is_current():
            return
        sources = _sources()
        signature = _stat_signature(sources)
        source_hash = _source_hash(sources)
        lock_hash = hashlib.sha256((client_dir / "package-lock.json").read_bytes()).hexdigest()
        if _read(_install_stamp) != lock_hash:
            subprocess.run([npm, "ci"], cwd=client_dir, check=True)
            _install_stamp.write_text(lock_hash, encoding="utf-8")
        with tempfile.TemporaryDirectory(dir=build_dir) as staging:
            # npm appends these arguments to the build script's final command, `vite build`.
            subprocess.run(
                [npm, "run", "build", "--", "--outDir", staging], cwd=client_dir, check=True
            )
            for name in BUILD_OUTPUTS:
                target = build_dir / name
                if target.is_dir():
                    shutil.rmtree(target)
                os.replace(Path(staging, name), target)
        _write_stamp(source_hash, signature)


def ensure_client_is_built() -> None:
    """Build the client if this is a source checkout whose build is stale."""
    if (client_dir / "src").is_dir() and not is_current():
        print("(leika) Building the browser client...", file=sys.stderr)
        build_client()


if __name__ == "__main__":
    build_client()
