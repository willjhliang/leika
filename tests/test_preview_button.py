"""What only a preview button does: show rather than save, send a file on disk
ahead of a press or again once it changes, run each client's work in order,
and stream text and images ahead of the transfer. What it shares with the
download button is tested over both in ``test_download_button.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import queue
import re
import threading
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, TypeVar
from unittest import mock

import pytest
from PIL import Image

import leika
from leika import _file_transfer, _messages
from leika._file_transfer import PREVIEW_MAX_BYTES, iter_preview_text
from leika._gui_handles import GuiEvent, GuiPreviewButtonHandle
from leika._transport._websocket import ClientId

_M = TypeVar("_M")


class _Client:
    """A client that records each file a preview button sends it.

    It has no ``send_file_download`` and no ``add_notification``, so a preview
    that tried to save, or to tell anyone, would raise. Markdown registers its
    images with ``_server``.
    """

    def __init__(self, server: leika.Server) -> None:
        self._server = server
        self.gui = SimpleNamespace(_retire_scope=lambda: None)
        self.messages: list[_messages.Message] = []
        self._websock_connection = SimpleNamespace(queue_message=self.messages.append)
        #: Each file in order: disposition, name, contents, size limit, and the
        #: source and version the browser asks for it again with.
        self.sent: list[tuple[str, str, Any, int, str | None, str | None]] = []

    def flush(self) -> None:
        pass

    def messages_of(self, kind: type[_M]) -> list[_M]:
        return [message for message in self.messages if isinstance(message, kind)]

    def _send_file(
        self, filename: str, content: Any, chunk_size: int, disposition: str, **source: Any
    ) -> None:
        self._send_preview(filename, content, disposition=disposition, **source)

    def _send_preview(
        self,
        filename: str,
        content: Any,
        *,
        disposition: str,
        max_bytes: int,
        source_uuid: str | None,
        source_version: str | None,
    ) -> None:
        self.sent.append((disposition, filename, content, max_bytes, source_uuid, source_version))


#: Each way a button is asked for its file: a press opens a dialog, a reload
#: refills an open one, a warm sends it ahead of a press, and a watch resends
#: it if it changed since the version the dialog shows.
_ASKS: dict[str, Callable[[GuiPreviewButtonHandle, Any], None]] = {
    "press": lambda handle, client: handle._send(GuiEvent(client, 0, handle)),
    "reload": lambda handle, client: handle._send(GuiEvent(client, 0, handle), None, "reload"),
    "warm": lambda handle, client: handle._send_path(client, "warm"),
    "watch": lambda handle, client: handle._watch(client, "an older version"),
}


def _press(server: leika.Server, handle: GuiPreviewButtonHandle) -> _Client:
    client = _Client(server)
    _ASKS["press"](handle, client)
    return client


@pytest.mark.parametrize(
    ("content", "ask", "sent"),
    [
        # A press or reload sends the contents as resolved, running a function
        # each time; an oversized file still goes out, for the client to refuse.
        ("bytes", "press", "preview"),
        ("path", "press", "preview"),
        ("function", "press", "preview"),
        ("oversized", "press", "preview"),
        ("path", "reload", "reload"),
        ("function", "reload", "reload"),
        # Nobody pressed for a warm or a watch, so only a file on disk goes: a
        # function is the caller's code, and bytes have no version to hold a copy by.
        ("path", "warm", "warm"),
        ("path", "watch", "reload"),
        ("named path", "warm", "warm"),
        ("named path", "watch", "reload"),
        ("bytes", "warm", None),
        ("bytes", "watch", None),
        ("function", "warm", None),
        ("function", "watch", None),
        # A file missing (as while rewritten in place) or oversized is skipped
        # silently; the next watch or a press finds it.
        ("missing", "warm", None),
        ("missing", "watch", None),
        ("oversized", "warm", None),
        ("oversized", "watch", None),
    ],
)
def test_what_each_ask_sends(
    server: leika.Server,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    content: str,
    ask: str,
    sent: str | None,
) -> None:
    document = tmp_path / "notes.md"
    document.write_bytes(b"# hi\n")
    big = tmp_path / "big.md"
    big.write_bytes(b"x" * 100)
    calls: list[GuiEvent[Any]] = []

    def provide(event: GuiEvent[Any]) -> Path:
        calls.append(event)
        return document

    contents = {
        "bytes": b"# hi\n",
        "path": document,
        "named path": document,
        "function": provide,
        "oversized": big,
        "missing": tmp_path / "gone.md",
    }
    filename = {"bytes": "notes.md", "named path": "named.md"}.get(content)
    handle = server.gui.add_preview_button(
        "Look", contents[content], filename=filename, max_bytes=64
    )
    # An oversized file goes out as its path, never read whole.
    monkeypatch.setattr(Path, "read_bytes", mock.Mock(side_effect=AssertionError("read whole")))
    client = _Client(server)
    _ASKS[ask](handle, client)

    # Only a file on disk has a version, for the dialog to ask again with.
    version = handle._version()
    assert (version is not None) == (content in ("path", "named path", "oversized"))
    name, payload = (
        ("big.md", big) if content == "oversized" else (filename or "notes.md", b"# hi\n")
    )
    assert client.sent == ([] if sent is None else [(sent, name, payload, 64, handle.id, version)])
    assert [event.client for event in calls] == ([client] if content == "function" and sent else [])


def test_a_button_announces_the_file_it_knows_before_a_press(
    server: leika.Server, tmp_path: Path
) -> None:
    """The name and guessed type ride in the button's props, so a press opens
    the right viewer before the file arrives; a function's file without a
    name given is known only once it runs."""
    page = tmp_path / "report.html"
    handle = server.gui.add_preview_button("Look", page)

    def announced() -> tuple[str | None, str | None]:
        return handle._preview_filename, handle._preview_mime_type

    assert announced() == ("report.html", "text/html")
    handle.filename = "notes.md"
    assert announced() == ("notes.md", "text/markdown")
    handle.content = lambda _: page
    assert announced() == ("notes.md", "text/markdown")
    handle.filename = None
    assert announced() == (None, None)
    handle.content = page
    assert announced() == ("report.html", "text/html")
    assert server.gui.add_download_button("Save", page)._preview_filename is None


def test_a_watch_resends_a_file_only_once_it_changes(server: leika.Server, tmp_path: Path) -> None:
    # A dialog left open asks once a second; an unchanged file costs nothing.
    document = tmp_path / "notes.txt"
    document.write_text("# hi\n")
    handle = server.gui.add_preview_button("Look", document)
    version = _press(server, handle).sent[0][5]
    client = _Client(server)
    handle._watch(client, version)  # type: ignore[arg-type]
    assert client.sent == []

    document.write_text("# hi\n\nRewritten.\n")
    handle._watch(client, version)  # type: ignore[arg-type]
    [(disposition, _, content, _, _, rewritten)] = client.sent
    assert (disposition, content) == ("reload", document)
    assert rewritten not in (None, version)


@pytest.mark.parametrize("figure_directory", ["figures", "../figures"])
def test_a_markdown_files_images_are_linked_by_url(
    server: leika.Server, tmp_path: Path, figure_directory: str
) -> None:
    # The browser gets the document as a blob with no base URL, so images
    # beside the file are registered with the server and linked by URL. One
    # that cannot be read keeps its reference, broken as it would be anywhere.
    docs = tmp_path / "docs"
    docs.mkdir()
    figure = docs / figure_directory / "plot.png"
    figure.parent.mkdir()
    Image.new("RGB", (1, 1)).save(figure)
    document = docs / "notes.md"
    document.write_text(
        f"# Results\n\n![plot]({figure_directory}/plot.png)\n\n"
        "Text with (parentheses) between figures.\n\n"
        f"![plot again]({figure_directory}/plot.png)\n\n![gone](figures/missing.png)\n"
    )
    handle = server.gui.add_preview_button("Look", document)
    with pytest.warns(UserWarning, match="missing.png"):
        [(_, filename, content, limit, _, _)] = _press(server, handle).sent

    assert (filename, limit) == ("notes.md", PREVIEW_MAX_BYTES)
    text = content.decode()
    asset = re.search(r"/leika-assets/[^?)]*\.png", text)
    assert asset is not None
    # The declared size rides along so the browser can reserve the figure's
    # room before it arrives; serving ignores the query.
    url = f"{asset.group(0)}?w=1&h=1"
    assert re.findall(r"!\[[^]]*\]\(([^)]*)\)", text) == [url, url, "figures/missing.png"]
    assert "base64" not in text
    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}{url}") as response:
        assert response.read() == figure.read_bytes()
        assert response.headers["Content-Type"] == "image/png"


def test_an_asset_url_is_the_hash_of_one_read(
    server: leika.Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The URL moves only when the bytes do, and the picture size comes from
    # the same read as the digest rather than another one.
    asset = tmp_path / "plot.png"
    Image.new("RGB", (1, 1)).save(asset)
    reads: list[Path] = []
    read_bytes = Path.read_bytes

    def counted(path: Path) -> bytes:
        if path == asset:
            reads.append(path)
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", counted)
    first = server._websock_server.register_http_asset(asset)
    assert first.pixel_size == (1, 1)
    assert server._websock_server.register_http_asset(asset) == first
    assert len(reads) == 2, "pixel-size detection performed an extra file read"
    asset.write_bytes(b"two, longer")
    assert server.register_http_asset(asset) != first.url


class _Work:
    """Stands in for buttons' sending, recording the work each runs as
    (button, client, kind) and holding every warm until released."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *handles: GuiPreviewButtonHandle) -> None:
        self.done: queue.Queue[tuple[GuiPreviewButtonHandle, Any, str]] = queue.Queue()
        self.warming = threading.Event()
        self.release = threading.Event()
        for handle in handles:
            self._stand_in(monkeypatch, handle)

    def _stand_in(self, monkeypatch: pytest.MonkeyPatch, handle: GuiPreviewButtonHandle) -> None:
        def send(event: GuiEvent[Any], request: Any = None, disposition: str = "preview") -> None:
            self.done.put((handle, event.client, disposition))

        def send_path(client: Any, disposition: str) -> None:
            self.warming.set()
            if not self.release.wait(5.0):
                raise AssertionError("the test did not release the warm")
            self.done.put((handle, client, disposition))

        def watch(client: Any, version: str | None) -> None:
            self.done.put((handle, client, "watch"))

        monkeypatch.setattr(handle, "_send", send)
        monkeypatch.setattr(handle, "_send_path", send_path)
        monkeypatch.setattr(handle, "_watch", watch)


def _connect(server: leika.Server, client_id: ClientId) -> _Client:
    """A client the server counts as connected, so the GUI takes its messages."""
    client = _Client(server)
    with server._client_lock:
        server._connected_clients[client_id] = client  # type: ignore[assignment]
    return client


def _deliver(
    server: leika.Server, client_id: ClientId, handle: GuiPreviewButtonHandle, kind: str
) -> None:
    """Hand the GUI one preview message from a browser."""
    message = {
        "warm": _messages.GuiPreviewWarmMessage(handle.id),
        "press": _messages.GuiUpdateMessage(handle.id, {"value": True}),
        "reload": _messages.GuiPreviewReloadMessage(handle.id),
        "watch": _messages.GuiPreviewWatchMessage(handle.id, "old-version"),
    }[kind]
    asyncio.run(server.gui._handle_message(client_id, message))


@pytest.mark.parametrize("disconnect", [False, True])
def test_one_clients_work_runs_in_order_until_it_disconnects(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch, disconnect: bool
) -> None:
    # A slow old operation must not land after a newer request. A watch is
    # advisory, so it is dropped while other work is pending. Disconnecting
    # drops the queue, and the dropped press reopens the button.
    handle = server.gui.add_preview_button("Look", b"x", filename="x.txt")
    client_id = ClientId(17)
    client = _connect(server, client_id)
    work = _Work(monkeypatch, handle)
    try:
        _deliver(server, client_id, handle, "warm")
        assert work.warming.wait(2.0)
        with server.gui._lock:
            worker = handle._queues[client_id].worker
        for kind in ("press", "reload", "reload", "watch"):
            _deliver(server, client_id, handle, kind)
        assert handle._busy is True
        if disconnect:
            asyncio.run(server._on_disconnect(SimpleNamespace(client_id=client_id)))  # type: ignore[arg-type]
            with server.gui._lock:
                assert client_id not in handle._queues
            assert handle._busy is False
    finally:
        work.release.set()

    assert worker is not None
    worker.result(timeout=2.0)
    ran = ["warm"] if disconnect else ["warm", "preview", "reload", "reload"]
    assert list(work.done.queue) == [(handle, client, kind) for kind in ran]
    assert handle._busy is False


def test_work_for_other_clients_and_buttons_does_not_wait(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = server.gui.add_preview_button("First", b"1", filename="1.txt")
    second = server.gui.add_preview_button("Second", b"2", filename="2.txt")
    one, two = _connect(server, ClientId(21)), _connect(server, ClientId(22))
    work = _Work(monkeypatch, first, second)
    try:
        _deliver(server, ClientId(21), first, "warm")
        assert work.warming.wait(2.0)
        _deliver(server, ClientId(22), first, "reload")
        _deliver(server, ClientId(21), second, "reload")
        done = {work.done.get(timeout=2.0) for _ in range(2)}
        assert done == {(first, two, "reload"), (second, one, "reload")}
    finally:
        work.release.set()


@pytest.mark.parametrize("kind", ["press", "reload"])
def test_a_failed_press_or_reload_closes_a_dialog_still_waiting_and_says_why(
    server: leika.Server, kind: str
) -> None:
    # A preview a reconnect or a page reload left waiting asks with a reload,
    # so a reload's failure must close it as a press's does; the browser
    # keeps a dialog that already shows a file.
    def fail(_: Any) -> bytes:
        raise OSError("source unavailable")

    handle = server.gui.add_preview_button("Look", fail, filename="notes.md")
    client_id = ClientId(23)
    client = _connect(server, client_id)
    notices: list[str] = []
    client.gui.add_notification = lambda title, *_: notices.append(title)
    _deliver(server, client_id, handle, kind)
    for _ in range(200):
        if notices:
            break
        threading.Event().wait(0.01)
    assert client.messages == [_messages.GuiPreviewCancelMessage(handle.id)]
    assert notices == ["Could not preview file"]


@pytest.mark.parametrize("size_bytes", [32 * 1024, 8 * 1024 * 1024])
def test_text_lead_reads_only_a_bounded_prefix(tmp_path: Path, size_bytes: int) -> None:
    path = tmp_path / "large.md"
    with path.open("wb") as stream:
        stream.write(b"# First screen\n" + b"a" * 8192)
        stream.truncate(size_bytes)
    real_open = open
    reads = []

    @contextlib.contextmanager
    def tracked_open(path, mode):
        with real_open(path, mode) as stream:
            tracked = mock.Mock(wraps=stream)
            try:
                yield tracked
            finally:
                reads.extend(tracked.read.call_args_list)

    with mock.patch.object(_file_transfer, "open", tracked_open, create=True):
        parts = iter_preview_text(path.name, path, size_bytes)
        with contextlib.closing(parts):  # type: ignore[type-var]
            _, size, _, text, _ = next(parts)
    assert reads == [mock.call(_file_transfer.PREVIEW_TEXT_LEAD_BYTES)]
    assert size == size_bytes
    assert text.startswith("# First screen")
    assert len(text) == _file_transfer.PREVIEW_TEXT_LEAD_BYTES


@pytest.mark.parametrize("from_path", [False, True])
def test_streamed_text_is_complete_ordered_and_utf8_safe(tmp_path: Path, from_path: bool) -> None:
    content = ("a" * 8191 + "😀" + "more text\n" * 12000).encode()
    path = tmp_path / "streamed.md"
    path.write_bytes(content)
    source = path if from_path else content
    parts = list(iter_preview_text("streamed.md", source, len(content)))
    assert len(parts) > 3
    assert [part[2] for part in parts] == list(range(len(parts)))
    # The lead stops short of the character its last byte would cut.
    assert parts[0][3] == "a" * 8191
    assert "".join(part[3] for part in parts) == content.decode()
    assert [part[4] for part in parts] == [False] * (len(parts) - 1) + [True]
    # Nothing for a file over the limit.
    assert list(iter_preview_text("streamed.md", source, len(content) - 1)) == []


@pytest.mark.parametrize(
    ("filename", "streamed"),
    [
        ("notes.md", True),
        ("notes.txt", True),
        # A page is drawn only once complete, and any other file is offered
        # as a download, so neither is read ahead. (A name the host's MIME
        # table types as text/plain is writing, such as a log on macOS.)
        ("report.html", False),
        ("readings.csv", False),
        ("config.json", False),
        ("field.png", False),
    ],
)
def test_only_writing_streams_its_text_ahead(filename: str, streamed: bool) -> None:
    parts = list(iter_preview_text(filename, b"# Notes\n", 64))
    assert [part[3] for part in parts] == (["# Notes\n"] if streamed else [])


def _open(server: leika.Server, handle: GuiPreviewButtonHandle, cached_key: str | None) -> _Client:
    """Press as a browser holding a copy under ``cached_key`` does."""
    client = _Client(server)
    request = _messages.GuiPreviewOpenMessage(handle.id, "request", cached_key)
    handle._send(GuiEvent(client, 0, handle), request)  # type: ignore[arg-type]
    return client


def _ready(client: _Client) -> _messages.GuiPreviewReadyMessage:
    [ready] = client.messages_of(_messages.GuiPreviewReadyMessage)
    return ready


def test_reopening_identical_markdown_runs_the_function_but_resends_nothing(
    server: leika.Server,
) -> None:
    calls = []
    contents = [b"# First version\n"]

    def provide(_: GuiEvent[Any]) -> bytes:
        calls.append(True)
        return contents[-1]

    handle = server.gui.add_preview_button("Report", provide, filename="report.md")
    key = _ready(_open(server, handle, None)).cache_key
    assert key is not None
    again = _open(server, handle, key)
    assert len(calls) == 2
    assert (again.sent, again.messages) == ([], [_ready(again)])
    assert _ready(again).reused is True

    contents.append(b"# Newer version\n")
    changed = _open(server, handle, key)
    assert changed.sent == [
        ("preview", "report.md", b"# Newer version\n", PREVIEW_MAX_BYTES, handle.id, None)
    ]
    assert _ready(changed).reused is False
    assert _ready(changed).cache_key != key

    # A rename changes the download and document identity even with equal bytes.
    handle.filename = "renamed.md"
    assert _ready(_open(server, handle, _ready(changed).cache_key)).reused is False


def test_reopening_markdown_revalidates_images_even_when_document_is_unchanged(
    server: leika.Server, tmp_path: Path
) -> None:
    document = tmp_path / "report.md"
    document.write_text("# Report\n\n![Figure](figure.png)\n")
    figure = tmp_path / "figure.png"
    Image.new("RGB", (8, 6), "red").save(figure)
    handle = server.gui.add_preview_button("Report", document)
    first = _open(server, handle, None)
    key, version = _ready(first).cache_key, _ready(first).source_version
    assert _ready(_open(server, handle, key)).reused is True

    Image.new("RGB", (8, 6), "blue").save(figure)
    changed = _open(server, handle, key)
    assert _ready(changed).source_version == version
    assert _ready(changed).reused is False
    assert _ready(changed).cache_key != key
    assert changed.sent[0][2] != first.sent[0][2]


@pytest.mark.parametrize(("ask", "disposition"), [("press", "preview"), ("warm", "warm")])
def test_images_are_announced_in_order_before_later_ones_are_prepared(
    server: leika.Server,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ask: str,
    disposition: str,
) -> None:
    document = tmp_path / "report.md"
    document.write_text(
        "# Report\n\n![First](first.png)\n![Again](first.png)\n![Later](later.png)\n"
    )
    for name in ("first.png", "later.png"):
        Image.new("RGB", (8, 6), "red").save(tmp_path / name)
    handle = server.gui.add_preview_button("Report", document)
    client = _Client(server)
    register = server._websock_server.register_http_asset
    registered = []

    def inspected(path: Path, **kwargs: Any):
        registered.append(path.name)
        if path.name == "later.png":
            # The first figure is out, on the finished text stream; the file is not.
            [image] = client.messages_of(_messages.GuiPreviewImageMessage)
            text = client.messages_of(_messages.GuiPreviewTextMessage)
            assert (image.source, image.stream_uuid) == ("first.png", text[0].stream_uuid)
            assert image.url.startswith("/leika-assets/")
            assert text[-1].done and client.sent == []
        return register(path, **kwargs)

    monkeypatch.setattr(server._websock_server, "register_http_asset", inspected)
    _ASKS[ask](handle, client)
    assert registered == ["first.png", "later.png"]
    images = client.messages_of(_messages.GuiPreviewImageMessage)
    assert [image.source for image in images] == ["first.png", "later.png"]
    # What goes out is the document with its figures linked.
    [(sent, _, content, _, _, _)] = client.sent
    assert sent == disposition
    assert b"/leika-assets/" in content
