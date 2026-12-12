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
from typing import Any

import pytest

import leika
from leika import _messages
from leika._gui_handles import GuiEvent
from leika._transport._websocket import ClientId

FILE_BUTTONS = pytest.mark.parametrize("factory", ["add_download_button", "add_preview_button"])


class _Client:
    """Records the file a press hands over, from either kind of button."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, Any]] = []
        self.options: list[dict[str, Any]] = []
        self._websock_connection = SimpleNamespace(queue_message=lambda message: None)

    def flush(self) -> None:
        pass

    def send_file_download(self, filename: str, content: Any, **options: Any) -> None:
        self.sent.append((filename, content))
        self.options.append(options)

    def _send_preview(self, filename: str, content: Any, **options: Any) -> None:
        self.sent.append((filename, content))


def _press(handle: Any) -> _Client:
    """Press the button the way a client would, and hand back that client."""
    client = _Client()
    handle._send(GuiEvent(client, 0, handle))  # type: ignore[arg-type]
    return client


@FILE_BUTTONS
def test_a_press_sends_bytes_a_path_or_what_a_function_returns(
    server: leika.Server, tmp_path: Path, factory: str
) -> None:
    make = getattr(server.gui, factory)
    path = tmp_path / "tmp-38f1.csv"
    path.write_bytes(b"t,v\n")
    presses: list[Any] = []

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
    made.content = b"second"
    made.filename = "b.txt"
    assert _press(made).sent == [("b.txt", b"second")]
    # `value` set from the server runs the same callbacks with nobody to send to.
    made._send(GuiEvent(None, None, made))


async def _async_provider(_: GuiEvent[Any]) -> bytes:
    return b"async"


class _AsyncCallable:
    async def __call__(self, _: GuiEvent[Any]) -> bytes:
        return b"async"


@FILE_BUTTONS
@pytest.mark.parametrize(
    ("content", "filename", "error", "match"),
    [
        # Nothing about bytes says what to call them.
        (b"a,b\n", None, ValueError, r"filename= is required.*passed to {factory}\(\)"),
        # A str could be the contents or a path; guessing sends the wrong file.
        ("notes.txt", "notes.txt", TypeError, "bytes, a Path"),
        (object(), "notes.txt", TypeError, "bytes, a Path"),
        (_async_provider, "notes.txt", TypeError, "synchronous"),
        (_AsyncCallable(), "notes.txt", TypeError, "synchronous"),
    ],
)
def test_contents_that_cannot_be_sent_are_refused_before_any_press(
    server: leika.Server, factory: str, content: Any, filename: Any, error: Any, match: str
) -> None:
    make, match = getattr(server.gui, factory), match.format(factory=factory)
    with pytest.raises(error, match=match):
        make("Look", content, filename=filename)
    handle = make("Look", Path("old.txt"), filename=filename)
    with pytest.raises(error, match=match):
        handle.content = content
    assert handle.content == Path("old.txt")


async def _late() -> bytes:
    return b"late"


@FILE_BUTTONS
@pytest.mark.parametrize(
    ("result", "filename", "error", "match"),
    [
        # Whether a function returns bytes or a path is known only once it has run.
        (lambda: b"a,b\n", None, ValueError, "no name to save under"),
        (object, "notes.txt", TypeError, "must return bytes or a Path"),
        (_late, "notes.txt", TypeError, "async providers are not supported"),
    ],
)
def test_a_functions_result_is_checked_on_press(
    server: leika.Server, factory: str, result: Any, filename: Any, error: Any, match: str
) -> None:
    returned = result()
    with pytest.raises(error, match=match):
        _press(getattr(server.gui, factory)("Look", lambda _: returned, filename=filename))
    # A coroutine is closed, not left to warn "never awaited".
    assert getattr(returned, "cr_frame", None) is None


def test_a_download_saves_at_once_and_is_busy_only_while_the_file_goes_out(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Saved on the client that pressed, not through the server-wide
    # `send_file_download`, and at once, since the press was already the ask.
    # A second click during a long export would run it again. Busy is drawn as
    # disabled without touching the caller's own `disabled`, and a failed
    # export must not leave the button dead for the session.
    seen: list[bool] = []

    def contents(event: leika.GuiEvent[Any]) -> bytes:
        seen.append(event.target._busy)
        if len(seen) > 1:
            raise RuntimeError("no data yet")
        return b"done"

    handle = server.gui.add_download_button("Export", contents, filename="n.txt")
    client = _Client()
    monkeypatch.setattr(server.gui, "_resolve_client", lambda _: client)
    press = _messages.GuiUpdateMessage(handle.id, {"value": True})
    asyncio.run(server.gui._handle_message(ClientId(1), press))
    assert (client.sent, client.options) == ([("n.txt", b"done")], [{"save_immediately": True}])
    asyncio.run(server.gui._handle_message(ClientId(1), press))
    assert "no data yet" in capsys.readouterr().err
    assert seen == [True, True]
    assert handle._busy is False and handle.disabled is False
