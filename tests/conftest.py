from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest

import leika
import leika._client_autobuild


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ignore a developer's trusted hosts, and never build the client."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(leika._client_autobuild, "ensure_client_is_built", lambda: None)


@pytest.fixture()
def server() -> Generator[leika.Server, None, None]:
    value = leika.Server(host="127.0.0.1", port=0, verbose=False)
    try:
        yield value
    finally:
        value.stop()
