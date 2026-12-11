"""What a file button does with a press.

Download and preview buttons are both ``_GuiFileButtonHandle``, so resolving
the contents, naming the file and refusing what cannot be sent are tested here
over both. The transfer itself is pinned in ``test_file_download.py``, and what
only a preview does in ``test_preview_button.py``.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Tuple

import pytest

import leika
from leika import _messages
from leika._gui_handles import GuiEvent
from leika._transport._websocket import ClientId

FILE_BUTTONS = pytest.mark.parametrize("factory", ["add_download_button", "add_preview_button"])


class _Client:
    """Records the file a press hands over, from either kind of button."""

    def __init__(self) -> None:
        self.sent: List[Tuple[str, Any]] = []
        self.kwargs: List[dict] = []
        self._websock_connection = SimpleNamespace(queue_message=lambda message: None)

    def flush(self) -> None:
        pass

    def send_file_download(self, filename: str, content: Any, **kwargs: Any) -> None:
        self.sent.append((filename, content))
        self.kwargs.append(kwargs)

    def _send_preview(self, filename: str, content: Any, **kwargs: Any) -> None:
        self.sent.append((filename, content))


def _press(handle: Any) -> _Client:
    """Press the button the way a client would, and hand back that client."""
    client = _Client()
    handle._send(GuiEvent(client, 0, handle))  # type: ignore[arg-type]
    return client


def test_a_download_saves_on_the_client_that_pressed(server: leika.Server) -> None:
    # Not the server-wide `send_file_download`, which reaches every browser;
    # and saved at once, since the press was already the ask.
    handle = server.gui.add_download_button("Export", b"a,b\n", filename="report.csv")
    client = _press(handle)
    assert client.sent == [("report.csv", b"a,b\n")]
    assert client.kwargs == [{"save_immediately": True}]
    # `value` set from the server runs the same callbacks with nobody to send to.
    handle._send(GuiEvent(None, None, handle))


@FILE_BUTTONS
def test_contents_can_be_bytes_a_path_or_a_function(
    server: leika.Server, tmp_path: Path, factory: str
) -> None:
    make = getattr(server.gui, factory)
    path = tmp_path / "tmp-38f1.csv"
    path.write_bytes(b"t,v\n")
    presses: List[Any] = []

    def contents(event: leika.GuiEvent[Any]) -> bytes:
        presses.append(event)
        return f"press {len(presses)}".encode()

    assert _press(make("A", b"raw", filename="raw.txt")).sent == [("raw.txt", b"raw")]
    assert _press(make("B", path)).sent == [("tmp-38f1.csv", path)]
    assert _press(make("C", path, filename="readings.csv")).sent == [("readings.csv", path)]
    assert _press(make("D", lambda _: path)).sent == [("tmp-38f1.csv", path)]
    # A function makes the file when it is asked for, on every press.
    made = make("E", contents, filename="n.txt")
    assert _press(made).sent == [("n.txt", b"press 1")]
    assert _press(made).sent == [("n.txt", b"press 2")]


@FILE_BUTTONS
def test_contents_that_cannot_be_sent_are_refused_before_any_press(
    server: leika.Server, factory: str
) -> None:
    make = getattr(server.gui, factory)

    async def async_provider(_: GuiEvent[Any]) -> bytes:
        return b"async"

    class AsyncCallable:
        async def __call__(self, _: GuiEvent[Any]) -> bytes:
            return b"async"

    # Nothing about bytes says what to call them.
    with pytest.raises(ValueError, match="filename= is required"):
        make("Look", b"a,b\n")
    # A str could be the contents or a path; guessing sends the wrong file.
    for invalid in ("notes.txt", object()):
        with pytest.raises(TypeError, match="bytes, a Path"):
            make("Look", invalid, filename="notes.txt")
    for invalid in (async_provider, AsyncCallable()):
        with pytest.raises(TypeError, match="synchronous"):
            make("Look", invalid, filename="notes.txt")

    handle = make("Look", b"old", filename="notes.txt")
    with pytest.raises(TypeError, match="bytes, a Path"):
        handle.content = object()
    assert handle.content == b"old"


@FILE_BUTTONS
def test_a_functions_result_is_checked_on_press(server: leika.Server, factory: str) -> None:
    make = getattr(server.gui, factory)
    # Whether a function returns bytes or a path is known only once it has run.
    with pytest.raises(ValueError, match="no name to save under"):
        _press(make("A", lambda _: b"a,b\n"))
    with pytest.raises(TypeError, match="must return bytes or a Path"):
        _press(make("B", lambda _: object(), filename="notes.txt"))

    async def produced() -> bytes:
        return b"late"

    coroutine = produced()
    with pytest.raises(TypeError, match="async providers are not supported"):
        _press(make("C", lambda _: coroutine, filename="notes.txt"))
    assert coroutine.cr_frame is None  # Closed, not left to warn "never awaited".


def test_a_download_button_is_busy_only_while_the_file_is_going_out(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A second click during a long export would run it again. Busy is drawn as
    # disabled without touching the caller's own `disabled`, and a failed
    # export must not leave the button dead for the session.
    seen: List[bool] = []

    def contents(event: leika.GuiEvent[Any]) -> bytes:
        seen.append(event.target._busy)
        return b"done"

    def failing(event: leika.GuiEvent[Any]) -> bytes:
        seen.append(event.target._busy)
        raise RuntimeError("no data yet")

    handle = server.gui.add_download_button("Export", contents, filename="n.txt")
    client = _Client()
    monkeypatch.setattr(server.gui, "_resolve_client", lambda _: client)
    press = _messages.GuiUpdateMessage(handle.id, {"value": True})

    asyncio.run(server.gui._handle_gui_updates(ClientId(1), press))
    assert client.sent == [("n.txt", b"done")]
    handle.content = failing
    asyncio.run(server.gui._handle_gui_updates(ClientId(1), press))
    assert "no data yet" in capsys.readouterr().err
    assert seen == [True, True]
    assert handle._busy is False and handle.disabled is False


def test_contents_and_filename_can_be_changed_afterwards(server: leika.Server) -> None:
    handle = server.gui.add_download_button("Export", b"first", filename="a.txt")
    handle.content = b"second"
    handle.filename = "b.txt"
    assert _press(handle).sent == [("b.txt", b"second")]
