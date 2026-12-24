"""What ``send_file_download`` and ``send_file_preview`` put on the wire, which
is what the browser (``MessageHandler.tsx``) branches on.

``ClientHandle`` does the work and ``Server`` fans out to its clients, so most
tests drive a ``ClientHandle`` over a recording connection rather than standing
up a websocket and a GUI api.
"""

from __future__ import annotations

import math
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterable, Iterator

import pytest

from leika import _messages
from leika import _server as server_impl
from leika._client_handle import ClientHandle
from leika._file_transfer import file_parts
from leika._transport._message_buffer import _FILE_TRANSFER_BUFFER_BYTES
from leika._transport._websocket import ClientId

TOO_LARGE = ("Too large to preview", "capture.bin is 2.0 KiB, over the 1.0 KiB preview limit.")


class _Connection:
    """A connection and its message buffer, recording what is queued and released."""

    event_loop = object()

    def __init__(self, deferred: bool) -> None:
        self.messages: list[Any] = []
        self.released: list[int] = []
        self.deferred = deferred
        self.open_for = math.inf
        """How many messages it takes before it closes."""
        self.on_reserve: Callable[[], object] = lambda: None

    def get_message_buffer(self) -> _Connection:
        return self

    def queue_message(self, message: Any) -> bool:
        if len(self.messages) >= self.open_for:
            return False
        self.messages.append(message)
        return True

    def queue_reserved_file_message(self, message: Any, size: int) -> bool:
        return self.queue_message(message)

    def reserve_file_bytes(self, size: int) -> bool:
        self.on_reserve()
        return True

    def release_file_bytes(self, size: int) -> None:
        self.released.append(size)

    def file_transfer_must_be_deferred(self) -> bool:
        # As inside an atomic block, where opening a path could wait on this
        # connection's own outbound drain.
        return self.deferred


class _Client(ClientHandle):
    """A client handle over a recording connection, whose deferred sends run
    only when the test calls them, as a pool worker would. Its recording state
    is public, so it sets attributes freely."""

    __setattr__ = object.__setattr__

    def __init__(self, deferred: bool = False) -> None:
        self.connection = _Connection(deferred)
        self.deferred_sends: list[Callable[[], object]] = []
        self.flushes = 0
        self.notifications: list[tuple[str, str]] = []
        executor = SimpleNamespace(submit=self._defer)
        self._websock_connection = self.connection  # type: ignore[assignment]
        self._server = SimpleNamespace(_thread_executor=executor)  # type: ignore[assignment]
        self._gui = SimpleNamespace(add_notification=self._notify)  # type: ignore[assignment]
        self._transfer_lock = threading.Lock()
        self._transfer_cancel_from_uuid = {}

    @property
    def messages(self) -> list[Any]:
        return self.connection.messages

    def flush(self) -> None:
        self.flushes += 1

    def _defer(self, send: Callable[[], object]) -> Any:
        self.deferred_sends.append(send)
        return SimpleNamespace(add_done_callback=lambda callback: None)

    def _notify(self, title: str, body: str = "", **_: Any) -> None:
        self.notifications.append((title, body))


def _sent(kind: str, filename: str, content: Any, **options: Any) -> _Client:
    """A client that was just sent one file with ``send_file_<kind>``."""
    client = _Client()
    getattr(client, f"send_file_{kind}")(filename, content, **options)
    return client


def _start(messages: list[Any]) -> _messages.FileTransferStartDownload:
    [start] = [m for m in messages if isinstance(m, _messages.FileTransferStartDownload)]
    return start


def _parts(messages: list[Any]) -> list[_messages.FileTransferPart]:
    return [m for m in messages if isinstance(m, _messages.FileTransferPart)]


def _broadcast_server(*clients: ClientHandle) -> server_impl.Server:
    server = server_impl.Server.__new__(server_impl.Server)
    server._client_lock = threading.RLock()
    server._connected_clients = dict(enumerate(clients))
    return server


def _fake_source(monkeypatch: pytest.MonkeyPatch, size: int, chunks: Iterable[bytes]) -> None:
    """Make every transfer read ``chunks`` from a file that announces ``size`` bytes."""

    @contextmanager
    def source(content: bytes | Path, chunk_size: int) -> Iterator[tuple[int, Iterator[bytes]]]:
        yield size, iter(chunks)

    monkeypatch.setattr("leika._client_handle.file_parts", source)


_BAD_NAMES = ("", "   ", ".", "..", "../secret.txt", r"..\secret.txt", "a\x00b", "a\nb", "x" * 256)

#: Wrong arguments, each with the send it goes to and what the error says the
#: argument "must be".
_REFUSED = [
    ("download", "save_immediately", (1, 0, "yes", None), TypeError, "a bool"),
    ("download", "chunk_size", (True, 1.5, "1024", None), TypeError, "an integer"),
    ("download", "chunk_size", (0, -1), ValueError, "a positive integer"),
    ("download", "chunk_size", (_FILE_TRANSFER_BUFFER_BYTES + 1,), ValueError, "at most"),
    ("download", "filename", _BAD_NAMES, ValueError, "a non-empty display name"),
    ("download", "filename", (123,), TypeError, "a string"),
    # A str could be the contents or a path, and picking one silently sends
    # the wrong file half the time.
    ("download", "content", ("hello",), TypeError, "bytes or a Path"),
    ("preview", "content", ("hello",), TypeError, "bytes or a Path"),
    ("preview", "max_bytes", (-1, True), ValueError, "a non-negative integer"),
]


@pytest.mark.parametrize("via", ["client", "server"])
@pytest.mark.parametrize(
    ("kind", "argument", "value", "error", "requirement"),
    [(kind, name, value, *rest) for kind, name, values, *rest in _REFUSED for value in values],
)
def test_bad_arguments_are_refused_before_anything_is_sent(
    via: str, kind: str, argument: str, value: Any, error: Any, requirement: str
) -> None:
    # The server checks before its fan-out, so the error surfaces with no
    # clients connected.
    client = _Client()
    sender = client if via == "client" else _broadcast_server()
    arguments = {"filename": "x.txt", "content": b"data", argument: value}
    with pytest.raises(error, match=f"{argument} must be {requirement}"):
        getattr(sender, f"send_file_{kind}")(**arguments)
    assert (client.messages, client.notifications) == ([], [])


@pytest.mark.parametrize(
    ("kind", "options", "filename", "disposition", "mime_type"),
    [
        # One transfer, three endings: the browser saves the file, offers it as
        # a link, or shows it.
        ("download", {}, "report.csv", "link", "text/csv"),
        ("download", {"save_immediately": True}, "report.csv", "save", "text/csv"),
        ("preview", {}, "notes.md", "preview", "text/markdown"),
        ("download", {}, "blob.unknownext", "link", "application/octet-stream"),
    ],
)
def test_the_start_says_what_to_do_with_the_file(
    kind: str, options: dict[str, Any], filename: str, disposition: str, mime_type: str
) -> None:
    client = _sent(kind, filename, b"# Title\n", **options)
    start = _start(client.messages)
    assert (start.disposition, start.mime_type) == (disposition, mime_type)
    assert b"".join(part.content for part in _parts(client.messages)) == b"# Title\n"


@pytest.mark.parametrize("from_path", [False, True])
@pytest.mark.parametrize(
    ("content", "chunk_size", "part_count"),
    [
        (bytes(range(256)) * 4, 100, 11),
        # An empty file is announced but has no parts, even at the largest part size.
        (b"", _FILE_TRANSFER_BUFFER_BYTES, 0),
    ],
)
def test_content_is_chunked_and_reassembles(
    tmp_path: Path, from_path: bool, content: bytes, chunk_size: int, part_count: int
) -> None:
    path = tmp_path / "report.csv"
    path.write_bytes(content)
    source = path if from_path else content
    messages = _sent("download", "report.csv", source, chunk_size=chunk_size).messages
    start, parts = _start(messages), _parts(messages)

    assert messages == [start, *parts]
    assert (start.filename, start.mime_type) == ("report.csv", "text/csv")
    assert (start.size_bytes, start.part_count) == (len(content), part_count)
    assert [part.part_index for part in parts] == list(range(part_count))
    assert all(part.transfer_uuid == start.transfer_uuid for part in parts)
    assert b"".join(part.content for part in parts) == content


@pytest.mark.parametrize("from_path", [False, True])
@pytest.mark.parametrize(
    ("size", "max_bytes", "sent"), [(2048, 1024, False), (1024, 1024, True), (0, 0, True)]
)
def test_a_file_over_the_preview_limit_is_described_rather_than_sent(
    tmp_path: Path, from_path: bool, size: int, max_bytes: int, sent: bool
) -> None:
    # Showing a file holds all of it in the tab; past some size that is a tab
    # that stops responding, with nothing on screen to say why.
    path = tmp_path / "capture.bin"
    path.write_bytes(b"x" * size)
    source = path if from_path else b"x" * size
    client = _sent("preview", "capture.bin", source, max_bytes=max_bytes)
    if sent:
        assert _start(client.messages).size_bytes == size
        assert client.notifications == []
    else:
        assert client.messages == []
        assert client.notifications == [TOO_LARGE]


@pytest.mark.parametrize("disposition", ["preview", "reload"])
def test_a_button_dialog_waiting_for_a_file_over_the_limit_is_cancelled(
    disposition: _messages.FileDisposition,
) -> None:
    client = _Client()
    client._send_preview(
        "report.md", b"too large", max_bytes=1, source_uuid="button", disposition=disposition
    )
    assert client.messages == [_messages.GuiPreviewCancelMessage("button")]
    assert client.notifications[0][0] == "Too large to preview"


def test_a_preview_limit_uses_the_source_opened_for_transfer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The limit is settled on the descriptor the transfer reads, so a path
    # replaced after a preliminary stat cannot slip past it.
    _fake_source(monkeypatch, 2048, [b"x" * 2048])
    client = _sent("preview", "capture.bin", b"small", max_bytes=1024)
    assert client.messages == []
    assert client.notifications == [TOO_LARGE]


def test_preview_flushes_metadata_before_reading_contents(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _Client()

    def chunks() -> Iterator[bytes]:
        assert client.flushes == 1
        assert len(client.messages) == 1
        assert _start(client.messages).disposition == "preview"
        yield b"report"

    _fake_source(monkeypatch, 6, chunks())
    client.send_file_preview("report.md", b"ignored")
    assert b"".join(part.content for part in _parts(client.messages)) == b"report"


@pytest.mark.parametrize("stop", ["the connection closes", "the browser aborts"])
def test_a_transfer_stops_after_its_start_and_releases_its_reservation(stop: str) -> None:
    client = _Client()
    if stop == "the connection closes":
        client.connection.open_for = 1
    else:
        # While a part waits for room, the browser's abort finds its transfer.
        server = _broadcast_server(client)

        def abort() -> None:
            transfer_uuid = _start(client.messages).transfer_uuid
            abort = _messages.FileTransferAbort(transfer_uuid, "browser rejected start")
            server._handle_file_transfer_abort(ClientId(0), abort)

        client.connection.on_reserve = abort
    client.send_file_download("data.bin", b"0123456789", chunk_size=2)

    assert [type(m) for m in client.messages] == [_messages.FileTransferStartDownload]
    assert client.connection.released == [2]
    assert client.flushes == 0
    assert client._transfer_cancel_from_uuid == {}


def test_an_interrupted_send_emits_a_terminal_abort(monkeypatch: pytest.MonkeyPatch) -> None:
    failure = OSError("/private/source.bin shrank\n" + "x" * 20_000)

    def chunks() -> Iterator[bytes]:
        yield b"first"
        raise failure

    _fake_source(monkeypatch, 10, chunks())
    client = _Client()
    with pytest.raises(OSError) as captured:
        client.send_file_preview("data.bin", b"ignored", chunk_size=5)

    assert captured.value is failure
    start, _, abort = client.messages
    assert [type(m) for m in client.messages] == [
        _messages.FileTransferStartDownload,
        _messages.FileTransferPart,
        _messages.FileTransferAbort,
    ]
    assert abort.transfer_uuid == start.transfer_uuid
    # The browser shows the reason, so it is short and names no server path.
    assert abort.reason == "The server could not complete this transfer."
    assert client.flushes == 3


@pytest.mark.skipif(os.name == "nt", reason="Windows does not permit renaming this CRT-open file")
def test_a_file_replaced_mid_send_is_still_sent_whole(tmp_path: Path) -> None:
    # A rotated log: the open descriptor still refers to the original, so the
    # bytes match the length already announced.
    path = tmp_path / "app.log"
    path.write_bytes(b"original contents")

    with file_parts(path, chunk_size=4) as (size_bytes, chunks):
        path.rename(tmp_path / "app.log.1")
        path.write_bytes(b"new")
        assert b"".join(chunks) == b"original contents"
    assert size_bytes == len(b"original contents")


def test_a_file_truncated_mid_send_says_so(tmp_path: Path) -> None:
    # The client waits for exactly the announced length, so a short read must
    # raise rather than hang the download. The file is large enough that the
    # rest cannot already sit in the reader's buffer.
    path = tmp_path / "app.log"
    path.write_bytes(b"x" * (1024 * 1024))

    with file_parts(path, chunk_size=4096) as (_, chunks):
        assert next(chunks) == b"x" * 4096
        with path.open("wb"):
            pass
        with pytest.raises(OSError, match="shrank while it was being sent"):
            list(chunks)


def test_a_missing_path_fails_in_the_caller_or_in_the_deferred_worker(tmp_path: Path) -> None:
    missing = tmp_path / "missing.bin"
    with pytest.raises(FileNotFoundError):
        _sent("download", "missing.bin", missing)

    # A deferred call returns before opening the path; the worker meets the error.
    client = _Client(deferred=True)
    client.send_file_download("missing.bin", missing)
    [send] = client.deferred_sends
    with pytest.raises(FileNotFoundError):
        send()


def test_server_sends_go_through_each_clients_own_path() -> None:
    first, second = _Client(), _Client(deferred=True)
    server = _broadcast_server(first, second)

    server.send_file_download("report.csv", b"a,b\n", save_immediately=True)
    assert _start(first.messages).disposition == "save"
    assert second.messages == []
    second.deferred_sends.pop()()
    assert _start(second.messages).disposition == "save"

    server.send_file_preview("capture.bin", b"x" * 2048, max_bytes=1024)
    assert first.notifications == [TOO_LARGE]
    second.deferred_sends.pop()()
    assert second.notifications == [TOO_LARGE]
