"""What only a preview button does: show rather than save, refuse a file too
large to hold in a tab, and keep an open dialog current. What it shares with
the download button is tested over both in ``test_download_button.py``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import re
import threading
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Tuple
from unittest import mock

import pytest
from PIL import Image

import leika
from leika import _file_preview, _messages
from leika._file_preview import iter_preview_text
from leika._file_transfer import PREVIEW_MAX_BYTES
from leika._gui_handles import GuiEvent, GuiPreviewButtonHandle
from leika._transport._websocket import ClientId


class _Client:
    """A client that records what it was asked to show.

    It has no ``send_file_download``, so a preview that tried to save would
    fail. ``_server`` is what a path-backed Markdown file registers images with.
    """

    def __init__(self, server: leika.Server | None = None) -> None:
        self._server = server
        self.messages: list[_messages.Message] = []
        self._websock_connection = SimpleNamespace(queue_message=self.messages.append)
        #: Every file sent to a dialog, in order: disposition, name, contents,
        #: size limit, and the source and version the dialog asks again with.
        self.shown: List[Tuple[str, str, Any, int, str | None, str | None]] = []
        self.warmed: List[Tuple[str, Any, str | None, str | None]] = []

    def flush(self) -> None:
        pass

    @property
    def previewed(self) -> List[Tuple[str, Any, int]]:
        """The files that opened a dialog."""
        return [(name, data, limit) for d, name, data, limit, _, _ in self.shown if d == "preview"]

    @property
    def reloaded(self) -> List[Tuple[str, Any, int]]:
        """The files that landed in a dialog already open."""
        return [(name, data, limit) for d, name, data, limit, _, _ in self.shown if d == "reload"]

    def _send_file(
        self, filename: str, content: Any, chunk_size: int, disposition: str, **kwargs: Any
    ) -> int | None:
        assert disposition == "warm"
        size = len(content) if isinstance(content, bytes) else content.stat().st_size
        if size > kwargs["max_bytes"]:
            return size
        self.warmed.append((filename, content, kwargs["source_uuid"], kwargs["source_version"]))
        return None

    def _send_preview(self, filename: str, content: Any, **kwargs: Any) -> None:
        self.shown.append(
            (
                kwargs.get("disposition", "preview"),
                filename,
                content,
                kwargs["max_bytes"],
                kwargs["source_uuid"],
                kwargs["source_version"],
            )
        )


def _press(handle: GuiPreviewButtonHandle, server: leika.Server | None = None) -> _Client:
    client = _Client(server)
    handle._send(GuiEvent(client, 0, handle))  # type: ignore[arg-type]
    return client


def _version(client: _Client) -> str | None:
    """The version the last file went out under."""
    return client.shown[-1][5]


def _watch(handle: GuiPreviewButtonHandle, version: str | None) -> _Client:
    client = _Client()
    handle._watch(client, version)  # type: ignore[arg-type]
    return client


def _one_pixel_png() -> bytes:
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
        "+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )


def _asset_url(document: bytes) -> str:
    """The bare asset path a document's first figure points at."""
    found = re.search(r"\(/leika-assets/[^?)]*", document.decode())
    assert found is not None
    return found.group(0)[1:]


def test_a_press_shows_the_file_under_its_size_limit(server: leika.Server) -> None:
    default = server.gui.add_preview_button("Look", b"# Title\n", filename="notes.md")
    limited = server.gui.add_preview_button("Look", b"data", filename="data.bin", max_bytes=2048)
    assert _press(default).previewed == [("notes.md", b"# Title\n", PREVIEW_MAX_BYTES)]
    assert _press(limited).previewed == [("data.bin", b"data", 2048)]


@pytest.mark.parametrize("figure_directory", ["figures", "../figures"])
def test_a_path_backed_markdown_preview_links_relative_images(
    server: leika.Server, tmp_path: Path, figure_directory: str
) -> None:
    # The browser gets the document as a blob with no base URL, so images
    # beside the file are registered with the server and linked by URL.
    docs = tmp_path / "docs"
    docs.mkdir()
    figures = docs / figure_directory
    figures.mkdir(parents=True)
    png = _one_pixel_png()
    figures.joinpath("plot.png").write_bytes(png)
    document = docs / "notes.md"
    document.write_text(
        f"# Results\n\n![plot]({figure_directory}/plot.png)\n\n"
        "Text with (parentheses) between figures.\n\n"
        f"![plot again]({figure_directory}/plot.png)\n"
    )

    handle = server.gui.add_preview_button("Look", document)
    filename, content, _ = _press(handle, server).previewed[0]

    assert filename == "notes.md"
    assert isinstance(content, bytes)
    urls = re.findall(r"!\[[^]]*\]\(([^)]*)\)", content.decode())
    assert len(urls) == 2 and urls[0] == urls[1]
    # The declared size rides along so the browser can reserve the figure's
    # room before it arrives; serving ignores the query.
    assert urls[0] == f"{_asset_url(content)}?w=1&h=1"
    assert _asset_url(content).startswith("/leika-assets/")
    assert _asset_url(content).endswith(".png")
    assert b"figures/plot.png" not in content
    assert b"base64" not in content
    with urllib.request.urlopen(f"http://127.0.0.1:{server.port}{urls[0]}") as response:
        assert response.read() == png
        assert response.headers["Content-Type"] == "image/png"


def test_oversized_path_markdown_is_not_read_before_preview_rejection(
    server: leika.Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = tmp_path / "notes.md"
    document.write_bytes(b"12345")
    handle = server.gui.add_preview_button("Look", document, max_bytes=4)

    def forbidden_read(self: Path) -> bytes:
        raise AssertionError("oversized Markdown was read before its size gate")

    monkeypatch.setattr(Path, "read_bytes", forbidden_read)
    assert _press(handle, server).previewed == [("notes.md", document, 4)]


def test_an_image_that_cannot_be_read_keeps_its_reference(
    server: leika.Server, tmp_path: Path
) -> None:
    # The document still shows, with the broken figure it would show anywhere.
    document = tmp_path / "notes.md"
    document.write_text("# Results\n\n![gone](figures/missing.png)\n")

    handle = server.gui.add_preview_button("Look", document)
    with pytest.warns(UserWarning, match="missing.png"):
        client = _press(handle, server)

    assert b"![gone](figures/missing.png)" in client.previewed[0][1]


def test_an_asset_url_is_the_hash_of_one_read(server: leika.Server, tmp_path: Path) -> None:
    # The URL moves only when the bytes do, and the picture size comes from
    # the same read as the digest rather than another one.
    asset = tmp_path / "plot.png"
    asset.write_bytes(_one_pixel_png())
    reads: List[Any] = []
    original = Path.read_bytes

    def counted(path: Path) -> bytes:
        if path == asset:
            reads.append(path)
        return original(path)

    with mock.patch.object(Path, "read_bytes", counted):
        first = server._websock_server.register_http_asset(asset)
        again = server._websock_server.register_http_asset(asset)

    assert first.pixel_size == (1, 1)
    assert again == first
    assert len(reads) == 2, "pixel-size detection performed an extra file read"
    asset.write_bytes(b"two, longer")
    assert server.register_http_asset(asset) != first.url


def test_a_press_stamps_only_a_file_on_disk_with_its_source_and_version(
    server: leika.Server, tmp_path: Path
) -> None:
    # The dialog is given only the transfer, so what it needs to ask for the
    # file again travels on it. Bytes cannot change behind the reader, and a
    # function's next answer is unknowable without running it, so neither is
    # stamped, and an unstamped file is never watched.
    document = tmp_path / "notes.txt"
    document.write_text("# hi\n")
    handle = server.gui.add_preview_button("Look", document)

    disposition, _, _, _, source_uuid, first = _press(handle).shown[0]
    assert (disposition, source_uuid) == ("preview", handle._impl.uuid)
    assert first is not None
    document.write_text("# hi\n\nAnd more.\n")
    assert _version(_press(handle)) not in (None, first)

    assert _version(_press(server.gui.add_preview_button("A", b"x", filename="a.txt"))) is None
    assert _version(_press(server.gui.add_preview_button("B", lambda _: document))) is None


def test_a_watch_resends_only_a_changed_file_within_the_limit(
    server: leika.Server, tmp_path: Path
) -> None:
    document = tmp_path / "notes.txt"
    document.write_text("# hi\n")
    handle = server.gui.add_preview_button("Look", document, max_bytes=64)
    version = _version(_press(handle))
    # A dialog left open asks once a second; an unchanged file costs nothing.
    assert _watch(handle, version).shown == []

    document.write_text("# hi\n\nRewritten.\n")
    client = _watch(handle, version)
    # Into the open dialog, as the press would send it, under its new version.
    assert client.reloaded == [("notes.txt", document, 64)]
    assert client.previewed == []
    assert _version(client) not in (None, version)

    # A file rewritten in place is briefly missing; blanking the preview for
    # that moment is worse than waiting for the next watch.
    document.unlink()
    assert _watch(handle, version).shown == []
    # Over the limit a press notifies; a watch every second must not, so it
    # simply stops sending.
    document.write_text("# hi\n" + "x" * 64)
    assert _watch(handle, version).shown == []


def test_a_function_runs_for_a_press_or_reload_but_never_a_watch_or_warm(
    server: leika.Server,
) -> None:
    # A function is the caller's code, with its own cost and side effects. A
    # dialog left open or a button scrolled past is not a press; a reload is,
    # and lands in the open dialog rather than opening another.
    answers: List[Any] = []

    def content(event: Any) -> bytes:
        answers.append(event)
        return f"# answer {len(answers)}\n".encode()

    handle = server.gui.add_preview_button("Look", content, filename="notes.md")
    client = _Client(server)
    handle._watch(client, None)  # type: ignore[arg-type]
    handle._warm(client)  # type: ignore[arg-type]
    assert (client.shown, client.warmed, answers) == ([], [], [])

    handle._send(GuiEvent(client, 0, handle))  # type: ignore[arg-type]
    handle._reload(GuiEvent(client, 0, handle))  # type: ignore[arg-type]
    assert client.previewed == [("notes.md", b"# answer 1\n", PREVIEW_MAX_BYTES)]
    assert client.reloaded == [("notes.md", b"# answer 2\n", PREVIEW_MAX_BYTES)]


def test_a_warm_holds_a_file_on_disk_and_otherwise_stays_silent(
    server: leika.Server, tmp_path: Path
) -> None:
    # A warm is the press's transfer sent early, held rather than shown. Bytes
    # have no version to address a held copy by; an oversized or missing file
    # warms nothing and, with nobody looking, tells nobody (this client has no
    # `add_notification`, so telling would raise).
    document = tmp_path / "notes.md"
    document.write_bytes(b"# hi\n")
    big = tmp_path / "big.md"
    big.write_bytes(b"x" * 100)
    handle = server.gui.add_preview_button("Look", document)
    client = _Client(server)
    for warmed in (
        handle,
        server.gui.add_preview_button("Bytes", b"# hi\n", filename="bytes.md"),
        server.gui.add_preview_button("Big", big, max_bytes=10),
        server.gui.add_preview_button("Gone", tmp_path / "gone.md"),
    ):
        warmed._warm(client)  # type: ignore[arg-type]

    [(filename, content, source_uuid, version)] = client.warmed
    assert (filename, content, source_uuid) == ("notes.md", b"# hi\n", handle._impl.uuid)
    assert version is not None
    assert client.shown == []


class _HeldWarm:
    """Stands in for a handle's warm, holding its preview queue until released."""

    def __init__(self, events: List[str]) -> None:
        self.events = events
        self.client: Any = None
        self.started = threading.Event()
        self.release = threading.Event()

    def __call__(self, client: Any) -> None:
        self.client = client
        self.events.append("warm:start")
        self.started.set()
        if not self.release.wait(5.0):
            raise AssertionError("test did not release the warm")
        self.events.append("warm:end")


def _deliver(
    server: leika.Server, client_id: ClientId, handle: GuiPreviewButtonHandle, kind: str
) -> None:
    """Hand the GUI one preview message from a browser."""
    gui = server.gui
    handler, message = {
        "warm": (gui._handle_gui_preview_warm, _messages.GuiPreviewWarmMessage(handle.id)),
        "press": (gui._handle_gui_updates, _messages.GuiUpdateMessage(handle.id, {"value": True})),
        "reload": (gui._handle_gui_preview_reload, _messages.GuiPreviewReloadMessage(handle.id)),
        "watch": (
            gui._handle_gui_preview_watch,
            _messages.GuiPreviewWatchMessage(handle.id, "old-version"),
        ),
    }[kind]
    asyncio.run(handler(client_id, message))  # type: ignore[operator]


def test_preview_work_for_one_client_and_source_is_fifo(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A slow old operation must not land after a newer request. A watch is
    # advisory, so it is dropped while other work is pending.
    handle = server.gui.add_preview_button("Look", b"x", filename="x.txt")
    client = _Client(server)
    client_id = ClientId(17)
    monkeypatch.setattr(server.gui, "_resolve_client", {client_id: client}.get)
    events: List[str] = []
    warm = _HeldWarm(events)
    done = threading.Event()

    def preview(event: GuiEvent[Any], request: Any) -> None:
        assert event.client is client
        events.append("preview")

    def reload(event: GuiEvent[Any]) -> None:
        assert event.client is client
        events.append("reload")
        if events.count("reload") == 2:
            done.set()

    monkeypatch.setattr(handle, "_warm", warm)
    monkeypatch.setattr(handle, "_send", preview)
    monkeypatch.setattr(handle, "_reload", reload)
    monkeypatch.setattr(handle, "_watch", lambda client, version: events.append("watch"))
    try:
        _deliver(server, client_id, handle, "warm")
        assert warm.started.wait(2.0)
        for kind in ("press", "reload", "reload", "watch"):
            _deliver(server, client_id, handle, kind)
    finally:
        warm.release.set()

    assert done.wait(2.0)
    assert warm.client is client
    assert events == ["warm:start", "warm:end", "preview", "reload", "reload"]


def test_preview_work_is_independent_across_clients_and_sources(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = server.gui.add_preview_button("First", b"1", filename="1.txt")
    second = server.gui.add_preview_button("Second", b"2", filename="2.txt")
    first_client, second_client = _Client(server), _Client(server)
    first_id, second_id = ClientId(21), ClientId(22)
    clients = {first_id: first_client, second_id: second_client}
    monkeypatch.setattr(server.gui, "_resolve_client", clients.get)
    warm = _HeldWarm([])
    other_client_done = threading.Event()
    other_source_done = threading.Event()

    def first_reload(event: GuiEvent[Any]) -> None:
        if event.client is second_client:
            other_client_done.set()

    def second_reload(event: GuiEvent[Any]) -> None:
        if event.client is first_client:
            other_source_done.set()

    monkeypatch.setattr(first, "_warm", warm)
    monkeypatch.setattr(first, "_reload", first_reload)
    monkeypatch.setattr(second, "_reload", second_reload)
    try:
        _deliver(server, first_id, first, "warm")
        assert warm.started.wait(2.0)
        _deliver(server, second_id, first, "reload")
        _deliver(server, first_id, second, "reload")
        assert other_client_done.wait(2.0)
        assert other_source_done.wait(2.0)
    finally:
        warm.release.set()


def test_disconnecting_drops_queued_preview_work(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = server.gui.add_preview_button("Look", b"x", filename="x.txt")
    client = _Client(server)
    client_id = ClientId(29)
    monkeypatch.setattr(server.gui, "_resolve_client", {client_id: client}.get)
    client.gui = SimpleNamespace(_retire_scope=lambda: None)  # type: ignore[attr-defined]
    with server._client_lock:
        server._connected_clients[client_id] = client  # type: ignore[assignment]
    events: List[str] = []
    warm = _HeldWarm(events)
    monkeypatch.setattr(handle, "_warm", warm)
    monkeypatch.setattr(handle, "_send", lambda event, request: events.append("preview"))
    monkeypatch.setattr(handle, "_reload", lambda event: events.append("reload"))
    try:
        _deliver(server, client_id, handle, "warm")
        assert warm.started.wait(2.0)
        _deliver(server, client_id, handle, "press")
        assert handle._busy is True
        _deliver(server, client_id, handle, "reload")
        _deliver(server, client_id, handle, "reload")
        with server.gui._preview_work_lock:
            worker = server.gui._preview_work_from_key[(client_id, handle.id)].worker
        asyncio.run(server._on_disconnect(SimpleNamespace(client_id=client_id)))  # type: ignore[arg-type]
        with server.gui._preview_work_lock:
            assert (client_id, handle.id) not in server.gui._preview_work_from_key
        # The dropped press reopens the button.
        assert handle._busy is False
    finally:
        warm.release.set()

    assert worker is not None
    worker.result(timeout=2.0)
    assert events == ["warm:start", "warm:end"]


@pytest.mark.parametrize("size_bytes", [32 * 1024, 8 * 1024 * 1024])
def test_text_lead_reads_only_a_bounded_prefix(tmp_path: Path, size_bytes: int) -> None:
    path = tmp_path / "large.md"
    with path.open("wb") as stream:
        stream.write(b"# First screen\n" + b"a" * 8192)
        stream.truncate(size_bytes)
    original_open = open
    reads = []

    @contextlib.contextmanager
    def tracked_open(path, mode):
        with original_open(path, mode) as stream:
            tracked = mock.Mock(wraps=stream)
            try:
                yield tracked
            finally:
                reads.extend(tracked.read.call_args_list)

    with mock.patch.object(_file_preview, "open", tracked_open, create=True):
        with contextlib.closing(iter_preview_text(path.name, path, size_bytes)) as parts:
            lead = next(parts)
    assert reads == [mock.call(_file_preview.PREVIEW_TEXT_LEAD_BYTES)]
    assert lead is not None
    assert lead[1] == size_bytes
    assert lead[3].startswith("# First screen")
    assert len(lead[3]) == _file_preview.PREVIEW_TEXT_LEAD_BYTES


def test_text_lead_does_not_cut_a_utf8_character() -> None:
    data = b"a" * 8191 + "😀".encode()
    lead = next(iter_preview_text("report.txt", data, len(data)))
    assert lead is not None
    assert lead[3] == "a" * 8191
    assert list(iter_preview_text("report.txt", data, 10)) == []
    assert list(iter_preview_text("image.png", data, len(data))) == []


@pytest.mark.parametrize("path_backed", [True, False])
def test_streamed_text_is_complete_ordered_and_utf8_safe(tmp_path: Path, path_backed: bool) -> None:
    content = ("a" * 8191 + "😀" + "more text\n" * 12000).encode()
    path = tmp_path / "streamed.md"
    path.write_bytes(content)
    parts = list(iter_preview_text(path.name, path if path_backed else content, len(content)))
    assert len(parts) > 3
    assert [part[2] for part in parts] == list(range(len(parts)))
    assert "".join(part[3] for part in parts) == content.decode()
    assert parts[0][3] == "a" * 8191
    assert [part[4] for part in parts] == [False] * (len(parts) - 1) + [True]


def _open_cached(handle: GuiPreviewButtonHandle, server: leika.Server, key: str | None) -> _Client:
    client = _Client(server)
    handle._send(
        GuiEvent(client, 0, handle),  # type: ignore[arg-type]
        _messages.GuiPreviewOpenMessage(handle._impl.uuid, "request", key),
    )
    return client


def _ready(client: _Client) -> _messages.GuiPreviewReadyMessage:
    return next(m for m in client.messages if isinstance(m, _messages.GuiPreviewReadyMessage))


def test_reopening_identical_markdown_revalidates_provider_without_resending(
    server: leika.Server,
) -> None:
    calls = []
    content = b"# First version\n"

    def provide(_):
        calls.append(True)
        return content

    handle = server.gui.add_preview_button("Report", provide, filename="report.md")
    key = _ready(_open_cached(handle, server, None)).cache_key
    assert key is not None
    again = _open_cached(handle, server, key)
    assert len(calls) == 2
    assert again.shown == []
    assert len(again.messages) == 1
    assert _ready(again).reused is True

    content = b"# Newer version\n"
    changed = _open_cached(handle, server, key)
    assert changed.previewed[0][1] == content
    assert _ready(changed).reused is False
    assert _ready(changed).cache_key != key

    # A rename changes the download and document identity even with equal bytes.
    handle.filename = "renamed.md"
    renamed = _open_cached(handle, server, _ready(changed).cache_key)
    assert _ready(renamed).reused is False


def test_reopening_markdown_revalidates_images_even_when_document_is_unchanged(
    server: leika.Server, tmp_path: Path
) -> None:
    document = tmp_path / "report.md"
    document.write_text("# Report\n\n![Figure](figure.png)\n")
    figure = tmp_path / "figure.png"
    Image.new("RGB", (8, 6), "red").save(figure)
    handle = server.gui.add_preview_button("Report", document)
    first = _open_cached(handle, server, None)
    key = _ready(first).cache_key
    version = _ready(first).source_version
    assert _ready(_open_cached(handle, server, key)).reused is True

    Image.new("RGB", (8, 6), "blue").save(figure)
    changed = _open_cached(handle, server, key)
    assert _ready(changed).source_version == version
    assert _ready(changed).reused is False
    assert _ready(changed).cache_key != key
    assert changed.previewed[0][1] != first.previewed[0][1]


@pytest.mark.parametrize("warming", [False, True])
def test_preview_publishes_images_in_order_before_later_images_are_prepared(
    server: leika.Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, warming: bool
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
    reads = []

    def inspected(path: Path, **kwargs: Any):
        reads.append(path.name)
        if path.name == "later.png":
            images = [m for m in client.messages if isinstance(m, _messages.GuiPreviewImageMessage)]
            assert [m.source for m in images] == ["first.png"]
            text = [m for m in client.messages if isinstance(m, _messages.GuiPreviewTextMessage)]
            assert text[-1].done
            assert images[0].stream_uuid == text[0].stream_uuid
            assert images[0].url.startswith("/leika-assets/")
            assert not client.shown and not client.warmed
        return register(path, **kwargs)

    monkeypatch.setattr(server._websock_server, "register_http_asset", inspected)
    if warming:
        handle._warm(client)  # type: ignore[arg-type]
    else:
        handle._send(GuiEvent(client, 0, handle))  # type: ignore[arg-type]
    assert reads == ["first.png", "later.png"]
    assert len([m for m in client.messages if isinstance(m, _messages.GuiPreviewImageMessage)]) == 2
