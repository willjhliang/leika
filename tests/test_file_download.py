"""What ``send_file_download`` and ``send_file_preview`` put on the wire, which
is what the browser (``MessageHandler.tsx``) branches on.

``ClientHandle`` does the work and ``Server`` fans out to its clients, so most
tests drive ``ClientHandle`` against a recording stand-in rather than standing
up a websocket and a GUI api.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Tuple

import pytest

import leika
from leika import _messages
from leika import _server as server_impl
from leika._client_handle import ClientHandle
from leika._file_transfer import file_parts
from leika._transport._message_buffer import _FILE_TRANSFER_BUFFER_BYTES

TOO_LARGE = ("Too large to preview", "capture.bin is 2.0 KiB, over the 1.0 KiB preview limit.")


class _RecordingBuffer:
    """Production-shaped buffer contract without asynchronous draining."""

    event_loop = object()

    def reserve_file_bytes(self, size: int) -> bool:
        return True

    def release_file_bytes(self, size: int) -> None:
        pass

    def file_transfer_must_be_deferred(self) -> bool:
        return False


class _RecordingConnection:
    def __init__(self) -> None:
        self.messages: List[Any] = []
        self.buffer = _RecordingBuffer()

    def get_message_buffer(self) -> _RecordingBuffer:
        return self.buffer

    def queue_message(self, message: Any) -> bool:
        self.messages.append(message)
        return True

    def queue_reserved_file_message(self, message: Any, size: int) -> bool:
        self.messages.append(message)
        return True


class _CloseAfterStartConnection(_RecordingConnection):
    def queue_message(self, message: Any) -> bool:
        if self.messages:
            return False
        return super().queue_message(message)

    def queue_reserved_file_message(self, message: Any, size: int) -> bool:
        return False


class _Client:
    """The members the sending methods touch, with the real sending methods."""

    _send_file = ClientHandle._send_file
    _send_download = ClientHandle._send_download
    _send_preview = ClientHandle._send_preview
    _run_file_transfer = ClientHandle._run_file_transfer
    _cancel_outgoing_file_transfer = ClientHandle._cancel_outgoing_file_transfer

    def __init__(self) -> None:
        self._websock_connection = _RecordingConnection()
        self._transfer_lock = threading.Lock()
        self._transfer_cancel_from_uuid: dict[str, threading.Event] = {}
        self.flushes = 0
        self.notifications: List[Tuple[str, str]] = []
        self.gui = SimpleNamespace(
            add_notification=lambda title, body="", **_: self.notifications.append((title, body))
        )

    @property
    def messages(self) -> List[Any]:
        return self._websock_connection.messages

    def flush(self) -> None:
        self.flushes += 1


class _PendingFuture:
    def add_done_callback(self, callback: Any) -> None:
        pass


class _RecordingExecutor:
    def __init__(self) -> None:
        self.callbacks: list[Any] = []

    def submit(self, callback: Any) -> _PendingFuture:
        self.callbacks.append(callback)
        return _PendingFuture()


def _deferring(client: _Client) -> _RecordingExecutor:
    """Defer the client's transfers to a recorded worker, as inside an atomic
    block or on the event loop, where opening a path could wait on this
    connection's own outbound drain."""
    executor = _RecordingExecutor()
    client._server = SimpleNamespace(_thread_executor=executor)  # type: ignore[attr-defined]
    client._websock_connection.buffer.file_transfer_must_be_deferred = lambda: True  # type: ignore[method-assign]
    return executor


def _broadcast_server(*clients: _Client) -> server_impl.Server:
    server = server_impl.Server.__new__(server_impl.Server)
    server._client_lock = threading.RLock()
    server._connected_clients = dict(enumerate(clients))  # type: ignore[arg-type]
    return server


def _download(filename: Any, content: Any, **kwargs: Any) -> _Client:
    client = _Client()
    ClientHandle.send_file_download(client, filename, content, **kwargs)  # type: ignore[arg-type]
    return client


def _preview(filename: str, content: Any, **kwargs: Any) -> _Client:
    client = _Client()
    ClientHandle.send_file_preview(client, filename, content, **kwargs)  # type: ignore[arg-type]
    return client


def _start(messages: List[Any]) -> _messages.FileTransferStartDownload:
    starts = [m for m in messages if isinstance(m, _messages.FileTransferStartDownload)]
    assert len(starts) == 1
    return starts[0]


def _parts(messages: List[Any]) -> List[_messages.FileTransferPart]:
    return [m for m in messages if isinstance(m, _messages.FileTransferPart)]


@pytest.mark.parametrize("value", [1, 0, "yes", None])
def test_save_immediately_requires_an_exact_bool(value: object) -> None:
    client = _Client()
    with pytest.raises(TypeError, match="save_immediately must be a bool"):
        ClientHandle.send_file_download(
            client,  # type: ignore[arg-type]
            "report.csv",
            b"data",
            save_immediately=value,  # type: ignore[arg-type]
        )
    assert client.messages == []


def test_the_start_says_what_to_do_with_the_file() -> None:
    # One transfer, three endings: the browser saves the file, offers it as a
    # link, or shows it.
    assert _start(_download("report.csv", b"a").messages).disposition == "link"
    saved = _download("report.csv", b"a", save_immediately=True)
    assert _start(saved.messages).disposition == "save"
    shown = _preview("notes.md", b"# Title\n")
    assert (_start(shown.messages).disposition, _start(shown.messages).mime_type) == (
        "preview",
        "text/markdown",
    )
    assert b"".join(part.content for part in _parts(shown.messages)) == b"# Title\n"
    unknown = _download("blob.unknownext", b"\x00\x01")
    assert _start(unknown.messages).mime_type == "application/octet-stream"


@pytest.mark.parametrize("from_path", [False, True])
def test_content_is_chunked_and_reassembles(tmp_path: Path, from_path: bool) -> None:
    content = bytes(range(256)) * 4
    path = tmp_path / "report.csv"
    path.write_bytes(content)
    messages = _download("report.csv", path if from_path else content, chunk_size=100).messages
    start, parts = _start(messages), _parts(messages)

    assert messages == [start, *parts]
    assert (start.filename, start.mime_type) == ("report.csv", "text/csv")
    assert start.size_bytes == len(content)
    assert start.part_count == len(parts)
    assert [part.part_index for part in parts] == list(range(len(parts)))
    assert all(part.transfer_uuid == start.transfer_uuid for part in parts)
    assert b"".join(part.content for part in parts) == content


def test_an_empty_file_sends_no_parts(tmp_path: Path) -> None:
    path = tmp_path / "empty.txt"
    path.write_bytes(b"")
    for content in (b"", path):
        messages = _download("empty.txt", content).messages
        assert (_start(messages).size_bytes, _start(messages).part_count) == (0, 0)
        assert _parts(messages) == []


def test_chunk_size_is_validated_per_client_and_on_the_server(server: leika.Server) -> None:
    # The server checks before its fan-out, so the error surfaces with no
    # clients connected.
    for chunk_size, error, match in (
        (True, TypeError, "chunk_size must be an integer"),
        (1.5, TypeError, "chunk_size must be an integer"),
        ("1024", TypeError, "chunk_size must be an integer"),
        (None, TypeError, "chunk_size must be an integer"),
        (0, ValueError, "positive integer"),
        (-1, ValueError, "positive integer"),
        (_FILE_TRANSFER_BUFFER_BYTES + 1, ValueError, "at most"),
    ):
        for send in (_download, server.send_file_download):
            with pytest.raises(error, match=match):
                send("x.txt", b"data", chunk_size=chunk_size)
    _download("x.txt", b"", chunk_size=_FILE_TRANSFER_BUFFER_BYTES)


def test_filename_and_contents_are_validated() -> None:
    for filename in (
        "",
        "   ",
        ".",
        "..",
        "../secret.txt",
        r"..\secret.txt",
        "bad\x00name",
        "bad\nname",
        "x" * 256,
    ):
        with pytest.raises((TypeError, ValueError)):
            _download(filename, b"data")
    with pytest.raises(TypeError, match="string"):
        _download(123, b"data")
    # A str could be the contents or a path, and picking one silently sends
    # the wrong file half the time.
    for send in (_download, _preview):
        with pytest.raises(TypeError, match="bytes or a Path"):
            send("notes.txt", "hello")
    for max_bytes in (-1, True):
        with pytest.raises(ValueError, match="non-negative integer"):
            _preview("notes.txt", b"hello", max_bytes=max_bytes)
    assert _start(_preview("empty.txt", b"", max_bytes=0).messages).size_bytes == 0


def test_a_file_over_the_preview_limit_is_described_rather_than_sent(tmp_path: Path) -> None:
    # Showing a file holds all of it in the tab; past some size that is a tab
    # that stops responding, with nothing on screen to say why.
    path = tmp_path / "capture.bin"
    path.write_bytes(b"x" * 2048)
    for content in (b"x" * 2048, path):
        client = _preview("capture.bin", content, max_bytes=1024)
        assert client.messages == []
        assert client.notifications == [TOO_LARGE]

    at_limit = _preview("capture.bin", b"x" * 1024, max_bytes=1024)
    assert _start(at_limit.messages).size_bytes == 1024
    assert at_limit.notifications == []

    # A button's dialog is already waiting for the file, so it is cancelled.
    client = _Client()
    client._send_preview("report.md", b"too large", max_bytes=1, source_uuid="button")
    assert client.messages == [_messages.GuiPreviewCancelMessage("button")]
    assert client.notifications[0][0] == "Too large to preview"


def test_a_preview_limit_uses_the_source_opened_for_transfer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The limit is settled on the descriptor the transfer reads, so a path
    # replaced after a preliminary stat cannot slip past it.
    @contextmanager
    def replaced_source(content: bytes | Path, chunk_size: int):
        yield 2048, iter([b"x" * 2048])

    monkeypatch.setattr("leika._client_handle.file_parts", replaced_source)
    client = _preview("capture.bin", b"small", max_bytes=1024)
    assert client.messages == []
    assert client.notifications == [TOO_LARGE]


def test_preview_flushes_metadata_before_reading_contents(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _Client()

    @contextmanager
    def slow_source(content: bytes | Path, chunk_size: int):
        def chunks():
            assert client.flushes == 1
            assert len(client.messages) == 1
            assert _start(client.messages).disposition == "preview"
            yield b"report"

        yield 6, chunks()

    monkeypatch.setattr("leika._client_handle.file_parts", slow_source)
    client._send_file("report.md", b"ignored", 6, "preview")
    assert b"".join(part.content for part in _parts(client.messages)) == b"report"


def test_transfer_stops_when_connection_closes_after_start() -> None:
    client = _Client()
    client._websock_connection = _CloseAfterStartConnection()
    ClientHandle.send_file_download(client, "data.bin", b"0123456789", chunk_size=2)  # type: ignore[arg-type]

    assert len(client.messages) == 1
    assert isinstance(client.messages[0], _messages.FileTransferStartDownload)
    assert client.flushes == 0


def test_browser_abort_cancels_download_and_releases_owned_reservation() -> None:
    client = _Client()

    class CancelOnReserveBuffer(_RecordingBuffer):
        def __init__(self) -> None:
            self.released: list[int] = []

        def reserve_file_bytes(self, size: int) -> bool:
            with client._transfer_lock:
                (cancelled,) = client._transfer_cancel_from_uuid.values()
            cancelled.set()
            return True

        def release_file_bytes(self, size: int) -> None:
            self.released.append(size)

    buffer = CancelOnReserveBuffer()
    client._websock_connection.buffer = buffer
    client._send_file("data.bin", b"0123456789", 2, "preview")

    assert len(client.messages) == 1
    assert isinstance(client.messages[0], _messages.FileTransferStartDownload)
    assert buffer.released == [2]
    assert client._transfer_cancel_from_uuid == {}


def test_incoming_abort_routes_to_the_matching_client_transfer() -> None:
    client = _Client()
    cancelled = threading.Event()
    client._transfer_cancel_from_uuid["transfer"] = cancelled
    _broadcast_server(client)._handle_file_transfer_abort(
        0, _messages.FileTransferAbort("transfer", "browser rejected start")
    )
    assert cancelled.is_set()


def test_an_interrupted_send_emits_a_terminal_abort(monkeypatch: pytest.MonkeyPatch) -> None:
    failure = OSError("/private/source.bin shrank\n" + "x" * 20_000)

    @contextmanager
    def interrupted_source(content: bytes | Path, chunk_size: int):
        def chunks():
            yield b"first"
            raise failure

        yield 10, chunks()

    monkeypatch.setattr("leika._client_handle.file_parts", interrupted_source)
    client = _Client()
    with pytest.raises(OSError) as captured:
        client._send_file("data.bin", b"ignored", 5, "preview")

    assert captured.value is failure
    start = _start(client.messages)
    assert isinstance(client.messages[1], _messages.FileTransferPart)
    abort = client.messages[-1]
    assert isinstance(abort, _messages.FileTransferAbort)
    assert abort.transfer_uuid == start.transfer_uuid
    # The browser shows the reason, so it is short and names no server path.
    assert abort.reason == "The server could not complete this transfer."
    assert len(abort.reason) <= 160
    assert "/private" not in abort.reason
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
        _download("missing.bin", missing)

    # A deferred call returns before opening the path; the worker meets the error.
    client = _Client()
    executor = _deferring(client)
    ClientHandle.send_file_download(client, "missing.bin", missing)  # type: ignore[arg-type]
    assert len(executor.callbacks) == 1
    with pytest.raises(FileNotFoundError):
        executor.callbacks[0]()


def test_server_sends_go_through_each_clients_own_path() -> None:
    first, second = _Client(), _Client()
    executor = _deferring(second)
    server = _broadcast_server(first, second)

    server.send_file_download("report.csv", b"a,b\n", save_immediately=True)
    assert _start(first.messages).disposition == "save"
    assert second.messages == []
    executor.callbacks.pop()()
    assert _start(second.messages).disposition == "save"

    server.send_file_preview("capture.bin", b"x" * 2048, max_bytes=1024)
    assert first.notifications == [TOO_LARGE]
    executor.callbacks.pop()()
    assert second.notifications == [TOO_LARGE]
    with pytest.raises(TypeError, match="bytes or a Path"):
        server.send_file_preview("notes.txt", "hello")  # type: ignore[arg-type]
