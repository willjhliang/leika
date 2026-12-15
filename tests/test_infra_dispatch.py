from __future__ import annotations

import asyncio
import contextlib
import gc
import threading
import time
from concurrent.futures import Future
from typing import Any

import msgspec.msgpack
import pytest
import zstandard
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection

from leika import _messages
from leika._transport import _websocket as websocket_impl
from leika._transport._message_buffer import AsyncMessageBuffer, MessageWindow
from leika._transport._websocket import (
    ClientId,
    FrameEncoder,
    WebsockClientConnection,
    WebsockServer,
    _message_producer,
    _run_connection_tasks,
)

from .serving import run_async, serving, wait_for, ws_connect


def _connect(server: WebsockServer, *subprotocols: str) -> ClientConnection:
    return ws_connect(f"ws://127.0.0.1:{server._port}", *subprotocols)


def _admitted(server: WebsockServer) -> bool:
    """Whether a new client is accepted and kept open."""
    with _connect(server) as websocket:
        try:
            websocket.recv(timeout=0.1)
        except TimeoutError:
            pass
        except ConnectionClosed:
            return False
    return True


def _decode_frame(frame: bytes | str) -> list[dict[str, Any]]:
    """Messages of one frame: a little-endian uint64 size, then zstd MessagePack."""
    assert isinstance(frame, bytes)
    size = int.from_bytes(frame[:8], "little")
    payload = zstandard.ZstdDecompressor().decompress(frame[8:], max_output_size=size)
    assert len(payload) == size
    return msgspec.msgpack.decode(payload)


def _close_code(websocket: ClientConnection) -> tuple[int, str]:
    """The close code and reason, after any frames sent before the close."""
    with pytest.raises(ConnectionClosed) as closed:
        while True:
            websocket.recv(timeout=2)
    assert closed.value.rcvd is not None
    return closed.value.rcvd.code, closed.value.rcvd.reason


def _replayed(websocket: ClientConnection) -> list[dict[str, Any]]:
    """The messages a new connection receives through its ``ReplayCompleteMessage``."""
    received: list[dict[str, Any]] = []
    while not received or received[-1]["type"] != "ReplayCompleteMessage":
        received.extend(_decode_frame(websocket.recv(timeout=2)))
    return received


def _ping(sent_ms: float = 1.0) -> bytes:
    return _messages.ClientPingMessage(sent_ms=sent_ms).encode()


async def _block(started: threading.Event, cancelled: threading.Event) -> None:
    started.set()
    try:
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        cancelled.set()
        raise


@run_async
async def test_connection_task_failure_cancels_and_awaits_siblings() -> None:
    failure = RuntimeError("consumer failed")
    started, finished = asyncio.Event(), asyncio.Event()

    async def fail() -> None:
        await started.wait()
        raise failure

    async def wait_forever() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            finished.set()

    with pytest.raises(RuntimeError) as captured:
        await _run_connection_tasks(fail(), wait_forever())
    assert captured.value is failure and finished.is_set()


def test_handlers_finish_each_message_in_order_despite_failures(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Server handlers run in registration order, then connection handlers, and
    # each message is fully handled, futures included, before the next.
    completion: Future[None] = Future()
    events: list[str] = []
    finished = threading.Event()

    def awaited(_: ClientId, message: _messages.ClientPingMessage) -> Future[None]:
        events.append(f"future {message.sent_ms:g}")
        return completion

    async def fail(_: ClientId, message: _messages.ClientPingMessage) -> None:
        events.append(f"fails {message.sent_ms:g}")
        raise RuntimeError("user callback failed")

    async def record(_: ClientId, message: _messages.ClientPingMessage) -> None:
        events.append(f"server {message.sent_ms:g}")
        await asyncio.sleep(0.01)
        events.append(f"server done {message.sent_ms:g}")

    async def on_connect(connection: WebsockClientConnection) -> None:
        def connection_handler(_: ClientId, message: _messages.ClientPingMessage) -> None:
            events.append(f"connection {message.sent_ms:g}")
            if message.sent_ms == 2:
                finished.set()

        connection.register_handler(_messages.ClientPingMessage, connection_handler)

    with serving(on_connect=on_connect) as server:
        for handler in (awaited, fail, record):
            server.register_handler(_messages.ClientPingMessage, handler)
        with _connect(server) as websocket:
            websocket.send(_ping(1.0))
            websocket.send(_ping(2.0))
            wait_for(lambda: bool(events))
            time.sleep(0.02)
            assert events == ["future 1"]
            # A handler registered mid-dispatch applies only to later messages.
            server.register_handler(_messages.ClientPingMessage, lambda *_: events.append("late"))
            completion.set_result(None)
            assert finished.wait(2)
    stages = ("future", "fails", "server", "server done")
    assert events == [
        *(f"{stage} 1" for stage in (*stages, "connection")),
        *(f"{stage} 2" for stage in stages),
        "late",
        "connection 2",
    ]
    assert "RuntimeError: user callback failed" in capsys.readouterr().err


@pytest.mark.parametrize("blocked", ["handler", "connect callback", "failing connect callback"])
def test_peer_close_cancels_blocked_work_and_runs_disconnect(
    blocked: str, capsys: pytest.CaptureFixture[str]
) -> None:
    started, cancelled, disconnected = threading.Event(), threading.Event(), threading.Event()

    async def block(*_: object) -> None:
        await _block(started, cancelled)

    async def on_connect(_: WebsockClientConnection) -> None:
        if blocked == "connect callback":
            await block()
        elif blocked == "failing connect callback":
            raise RuntimeError("connect callback failed")

    async def on_disconnect(_: WebsockClientConnection) -> None:
        disconnected.set()

    with serving(on_connect=on_connect, on_disconnect=on_disconnect) as server:
        server.register_handler(_messages.ClientPingMessage, block)
        with _connect(server) as websocket:
            if blocked == "failing connect callback":
                # A failed connect callback is reported; the connection stays live.
                assert _replayed(websocket)
                assert server.queue_message(_messages.PlotlyRuntimeMessage("still live", ""))
                server.flush()
                assert _decode_frame(websocket.recv(timeout=2))[-1]["url"] == "still live"
            else:
                websocket.send(_ping())
                assert started.wait(2)
        assert disconnected.wait(2)
        assert blocked == "failing connect callback" or cancelled.wait(2)
        wait_for(lambda: server._client_buffers == {})
    assert ("connect callback failed" in capsys.readouterr().err) == blocked.startswith("failing")


@pytest.mark.parametrize("blocked", ["handler", "connect callback"])
def test_keepalives_reach_a_browser_while_python_is_busy_with_it(
    monkeypatch: pytest.MonkeyPatch, blocked: str
) -> None:
    """An empty frame every keepalive interval tells a browser its connection
    lives, so one that hears nothing for longer knows it died. Neither a
    handler nor a connect callback that is still running holds it back."""
    monkeypatch.setattr(websocket_impl, "_KEEPALIVE_INTERVAL_SECONDS", 0.05)
    started, cancelled = threading.Event(), threading.Event()

    async def block(*_: object) -> None:
        await _block(started, cancelled)

    async def on_connect(_: WebsockClientConnection) -> None:
        if blocked == "connect callback":
            await block()

    with serving(on_connect=on_connect) as server:
        server.register_handler(_messages.ClientPingMessage, block)
        with _connect(server) as websocket:
            if blocked == "handler":
                assert _replayed(websocket)
                websocket.send(_ping())
            assert started.wait(2)
            assert [_decode_frame(websocket.recv(timeout=2)) for _ in range(3)] == [[]] * 3


def test_server_stop_cancels_a_blocked_disconnect_callback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(websocket_impl, "_SERVER_STOP_TIMEOUT_SECONDS", 2.0)
    started, cancelled = threading.Event(), threading.Event()

    async def on_disconnect(_: WebsockClientConnection) -> None:
        await _block(started, cancelled)

    with serving(on_disconnect=on_disconnect) as server:
        with _connect(server):
            pass
        assert started.wait(2)
        server.stop()
        assert cancelled.is_set()
        assert server._server_thread is not None and not server._server_thread.is_alive()


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        ("text frame", 1003),
        (b"\xc1", 1007),
        (msgspec.msgpack.encode({"type": "UnknownMessage", "value": "anything"}), 1007),
        (msgspec.msgpack.encode({"type": "ClientPingMessage", "sent_ms": "soon"}), 1007),
        (b"x" * 1025, 1009),
    ],
)
def test_bad_input_closes_only_its_connection(
    monkeypatch: pytest.MonkeyPatch,
    payload: str | bytes,
    expected_code: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A small limit keeps the unread remainder of an oversized frame from
    # stalling the close for websockets' ten-second close timeout.
    monkeypatch.setattr(websocket_impl, "_INCOMING_MESSAGE_LIMIT_BYTES", 1024)
    with serving() as server:
        with _connect(server) as healthy, _connect(server) as websocket:
            assert _replayed(healthy)
            # The server may close before an oversized frame is written.
            with contextlib.suppress(ConnectionClosed):
                websocket.send(payload)
            assert _close_code(websocket)[0] == expected_code

            # The listener and every other connection stay healthy.
            assert server.queue_message(_messages.PlotlyRuntimeMessage("after", ""))
            server.flush()
            assert _decode_frame(healthy.recv(timeout=2))[-1]["url"] == "after"
        assert _admitted(server)
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("subprotocol", "code", "reason"),
    [
        (None, 1013, "Server connection capacity reached"),
        ("", 1002, "Protocol mismatch"),
        ("leika-000000000000", 1002, "Protocol mismatch"),
        ("leika-v0.4.0+p000000000000", 1002, "Protocol mismatch"),
    ],
)
def test_rejected_connections_get_a_reason_and_release_their_slot(
    monkeypatch: pytest.MonkeyPatch, subprotocol: str | None, code: int, reason: str
) -> None:
    monkeypatch.setattr(websocket_impl, "_MAX_ACTIVE_CONNECTIONS", 1)
    with serving() as server:
        with contextlib.ExitStack() as stack:
            if subprotocol is None:
                # The one slot is taken.
                stack.enter_context(_connect(server))
                wait_for(lambda: len(server._client_buffers) == 1)
            with _connect(server, *(() if subprotocol is None else (subprotocol,))) as rejected:
                closed_code, closed_reason = _close_code(rejected)
            assert closed_code == code and closed_reason.startswith(reason)
            assert len(server._client_buffers) == (1 if subprotocol is None else 0)
        # The slot frees once the first connection's teardown finishes.
        wait_for(lambda: _admitted(server))


def test_page_views_defer_unseen_updates_over_real_websocket_transport() -> None:
    connections: dict[ClientId, WebsockClientConnection] = {}

    async def remember(connection: WebsockClientConnection) -> None:
        connections[connection.client_id] = connection

    def view(client_id: ClientId, message: _messages.PageViewMessage) -> None:
        connections[client_id].view_page(message.page_id)

    def update(page_id: str, title: str) -> _messages.ViewportPaneUpdateMessage:
        return _messages.ViewportPaneUpdateMessage(page_id, "pane", {"title": title})

    def receive(websocket: ClientConnection) -> list[tuple[str, Any]]:
        return [
            (message["type"].removesuffix("Message"), message.get("updates"))
            for message in _decode_frame(websocket.recv(timeout=2))
        ]

    with serving(on_connect=remember) as server:
        server.register_handler(_messages.PageViewMessage, view)
        assert server.queue_message(update("a", "a1")) and server.queue_message(update("b", "b1"))
        with _connect(server) as websocket:
            assert [message.get("updates") for message in _replayed(websocket)] == [
                {"title": "a1"},
                {"title": "b1"},
                None,
            ]
            connection = connections[ClientId(0)]
            websocket.send(_messages.PageViewMessage("a").encode())
            wait_for(lambda: connection.viewed_page() == "a")

            assert server.queue_message(update("b", "b2"))
            server.flush()
            with pytest.raises(TimeoutError):
                websocket.recv(timeout=0.2)
            assert server.queue_message(update("a", "a2"))
            server.flush()
            assert receive(websocket) == [("ViewportPaneUpdate", {"title": "a2"})]
            websocket.send(_messages.PageViewMessage("b").encode())
            assert receive(websocket) == [("ViewportPaneUpdate", {"title": "b2"})]

            # A hidden tab views no page.
            websocket.send(_messages.PageViewMessage(None).encode())
            wait_for(lambda: connection.viewed_page() is None)
            assert server.queue_message(update("b", "b3"))
            server.flush()
            with pytest.raises(TimeoutError):
                websocket.recv(timeout=0.2)


@run_async
async def test_closed_connection_refuses_state_messages() -> None:
    loop = asyncio.get_running_loop()
    local = AsyncMessageBuffer(loop, persistent_messages=False)
    connection = WebsockClientConnection(
        ClientId(1), local, AsyncMessageBuffer(loop, persistent_messages=True)
    )
    message = _messages.PlotlyRuntimeMessage("state", "")
    with connection.atomic():
        assert local.atomic_counter == 1
        connection.queue_messages_or_raise([message])
    assert local.atomic_counter == 0

    local.set_done()
    assert connection.queue_message(message) is False
    with pytest.raises(RuntimeError, match="closed connection"):
        connection.queue_message_or_raise(message)
    with pytest.raises(RuntimeError, match="closed connection"):
        connection.queue_messages_or_raise([message, message])


class _RecordingSocket:
    """Records sent frames; each ping returns a receipt the test resolves, or a resolved one."""

    def __init__(self, *, automatic_receipts: bool = False) -> None:
        self.frames: asyncio.Queue[bytes] = asyncio.Queue()
        self.receipts: asyncio.Queue[asyncio.Future[float]] = asyncio.Queue()
        self.automatic_receipts = automatic_receipts

    async def send(self, frame: bytes) -> None:
        self.frames.put_nowait(frame)

    async def ping(self) -> asyncio.Future[float]:
        receipt = asyncio.get_running_loop().create_future()
        if self.automatic_receipts:
            receipt.set_result(0.0)
        else:
            self.receipts.put_nowait(receipt)
        return receipt

    async def values(self) -> list[object]:
        """The slider values in the next frame."""
        frame = _decode_frame(await asyncio.wait_for(self.frames.get(), timeout=1))
        return [
            message["updates"]["value"]
            for message in frame
            if message["type"] != "ReplayCompleteMessage"
        ]


@run_async
async def test_backpressure_sends_newer_frames_after_each_receipt_without_blocking_others() -> None:
    buffer = AsyncMessageBuffer(asyncio.get_running_loop(), persistent_messages=True)
    slow, fast = _RecordingSocket(), _RecordingSocket(automatic_receipts=True)
    assert buffer.push(_messages.GuiUpdateMessage("slider", {"value": 0}))
    for client_id, socket in enumerate((slow, fast)):
        asyncio.ensure_future(_message_producer(socket, buffer, client_id))  # type: ignore[arg-type]
        assert await socket.values() == [0]
    receipt = await asyncio.wait_for(slow.receipts.get(), timeout=1)

    for value in range(1, 100):
        assert buffer.push(_messages.GuiUpdateMessage("slider", {"value": value}))
        buffer.flush()
        assert await fast.values() == [value]
    # Nothing more enters the slow socket before the peer's receipt; then
    # pending updates have coalesced to the newest.
    assert slow.frames.empty()
    receipt.set_result(0.0)
    assert await slow.values() == [99]
    buffer.set_done()


@run_async
async def test_backpressure_holds_a_connection_local_buffer_until_receipt() -> None:
    buffer = AsyncMessageBuffer(asyncio.get_running_loop(), persistent_messages=False)
    socket = _RecordingSocket()
    assert buffer.push(_messages.GuiUpdateMessage("slider", {"value": 0}))
    asyncio.ensure_future(_message_producer(socket, buffer, 1))  # type: ignore[arg-type]
    assert await socket.values() == [0]
    receipt = await asyncio.wait_for(socket.receipts.get(), timeout=1)
    for value in range(1, 100):
        assert buffer.push(_messages.GuiUpdateMessage("slider", {"value": value}))
    buffer.flush()
    await asyncio.sleep(0.05)
    assert socket.frames.empty()
    receipt.set_result(0.0)
    assert await socket.values() == [99]
    buffer.set_done()


@run_async
async def test_an_idle_producer_keeps_neither_its_last_window_nor_its_frame() -> None:
    buffer = AsyncMessageBuffer(asyncio.get_running_loop(), persistent_messages=False)
    socket = _RecordingSocket(automatic_receipts=True)
    assert buffer.push(_messages.PlotlyRuntimeMessage("x" * 1_000_000, ""))
    producer = asyncio.ensure_future(_message_producer(socket, buffer, 1))  # type: ignore[arg-type]
    await asyncio.wait_for(socket.frames.get(), timeout=1)
    await asyncio.sleep(0.05)  # Past the batching delay: idle, waiting for a message.
    gc.collect()
    assert not [item for item in gc.get_objects() if isinstance(item, MessageWindow)]
    held = producer.get_coro().cr_frame.f_locals.values()  # type: ignore[union-attr]
    assert not [value for value in held if isinstance(value, bytes)]
    buffer.set_done()
    await producer


@run_async
async def test_frames_reuse_bytes_encoded_once_at_push(monkeypatch: pytest.MonkeyPatch) -> None:
    encoded: list[_messages.Message] = []
    encode = _messages.Message.encode
    monkeypatch.setattr(
        _messages.Message, "encode", lambda message: encoded.append(message) or encode(message)
    )
    buffer = AsyncMessageBuffer(asyncio.get_running_loop(), persistent_messages=True)
    messages = [_messages.GuiUpdateMessage(uuid, {"value": 1}) for uuid in ("a", "b")]
    assert buffer.push_many(messages)
    for client_id in range(2):
        socket = _RecordingSocket(automatic_receipts=True)
        asyncio.ensure_future(_message_producer(socket, buffer, client_id))  # type: ignore[arg-type]
        assert await socket.values() == [1, 1]
    # Every client's frame is built from the bytes encoded at push.
    assert encoded == messages
    buffer.set_done()


@run_async
async def test_clients_sent_the_same_window_share_one_frame() -> None:
    buffer = AsyncMessageBuffer(asyncio.get_running_loop(), persistent_messages=True)
    frames = FrameEncoder(shared=True)
    sockets = [_RecordingSocket(automatic_receipts=True) for _ in range(3)]
    for client_id, socket in enumerate(sockets):
        asyncio.ensure_future(_message_producer(socket, buffer, client_id, frames))  # type: ignore[arg-type]
        await asyncio.wait_for(socket.frames.get(), timeout=1)
    assert buffer.push(_messages.GuiUpdateMessage("slider", {"value": 1}))
    sent = [await asyncio.wait_for(socket.frames.get(), timeout=1) for socket in sockets]
    # Compressed once, for every client.
    assert all(frame is sent[0] for frame in sent)
    assert _decode_frame(sent[0])[0]["updates"] == {"value": 1}
    buffer.set_done()


@run_async
async def test_a_replay_waits_for_a_receipt_only_after_its_last_window() -> None:
    buffer = AsyncMessageBuffer(
        asyncio.get_running_loop(), persistent_messages=True, max_window_size=2
    )
    assert buffer.push_many([_messages.GuiUpdateMessage(str(i), {"value": i}) for i in range(5)])
    socket = _RecordingSocket()
    asyncio.ensure_future(_message_producer(socket, buffer, 1))  # type: ignore[arg-type]
    sent = [_decode_frame(await asyncio.wait_for(socket.frames.get(), timeout=1)) for _ in range(3)]
    assert [len(frame) for frame in sent] == [2, 2, 2]
    assert sent[-1][-1]["type"] == "ReplayCompleteMessage"
    # One ping, after the replay's end; later windows wait for its receipt.
    receipt = await asyncio.wait_for(socket.receipts.get(), timeout=1)
    assert socket.receipts.empty()
    assert buffer.push(_messages.GuiUpdateMessage("0", {"value": 9}))
    await asyncio.sleep(0.05)
    assert socket.frames.empty()
    receipt.set_result(0.0)
    assert await socket.values() == [9]
    buffer.set_done()
