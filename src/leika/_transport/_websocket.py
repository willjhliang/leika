"""WebSocket and HTTP server on one port: connections, dispatch and framing."""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import errno
import http
import itertools
import logging
import operator
import threading
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from concurrent.futures import Future
from pathlib import Path
from typing import ContextManager, NewType, TypeVar, cast

import msgspec.json
import msgspec.msgpack
import websockets.exceptions
import websockets.legacy.server
import zstandard
from typing_extensions import override
from websockets import Headers
from websockets.headers import parse_subprotocol
from websockets.http11 import Request
from websockets.legacy.server import WebSocketServerProtocol
from websockets.protocol import State
from websockets.typing import Subprotocol

from .._async_errors import await_callback_result, print_async_exception
from .._messages import Message, decode_message
from ._auth import HttpPasswordGuard
from ._http import HttpRequestHandler
from ._http_assets import HttpAsset, HttpAssetRegistry
from ._http_security import HttpRequestPolicy
from ._message_buffer import AsyncMessageBuffer, QueuedMessage
from ._typescript import protocol_fingerprint
from ._viser_proxy import VISER_PROXY_PREFIX, ViserProxy

_WEBSOCKET_LOGGER = logging.getLogger("leika.websockets")
# Ordinary HTTP responses are served as rejected handshakes; don't log them.
_WEBSOCKET_LOGGER.addFilter(lambda record: record.getMessage() != "connection rejected (200 OK)")

_SERVER_STOP_TIMEOUT_SECONDS = 10.0
# How long a closing connection waits on the browser at each step of the
# close; one that has gone silent is then cut off.
_CLOSE_TIMEOUT_SECONDS = 0.5
# How often each browser is sent an empty frame. The browser has no other way
# to tell an idle connection from one that died without a close reaching it,
# as a sleeping laptop's or a dropped tunnel's does: it reconnects once it has
# heard nothing for three of these (`SILENCE_LIMIT_MS` in the client).
_KEEPALIVE_INTERVAL_SECONDS = 10.0
_INCOMING_MESSAGE_LIMIT_BYTES = 4 * 1024 * 1024
_INCOMING_MESSAGE_QUEUE_LIMIT = 4
_MAX_ACTIVE_CONNECTIONS = 128

ClientId = NewType("ClientId", int)
TMessage = TypeVar("TMessage", bound=Message)


async def _run_callback(callback: Callable[..., object], *args: object) -> None:
    """Run one callback without letting its failure suppress later peers."""
    try:
        await await_callback_result(callback(*args))
    except Exception as error:
        # Cancellation passes through: a peer close or server shutdown must
        # still retire in-flight work.
        print_async_exception(error)


class WebsockMessageHandler:
    """Message handlers and the outgoing queue of a server or one connection."""

    def __init__(self, message_buffer: AsyncMessageBuffer) -> None:
        self._message_buffer = message_buffer
        self._incoming_handlers: dict[type[Message], list[Callable[..., object]]] = {}

    def register_handler(
        self,
        message_cls: type[TMessage],
        callback: Callable[[ClientId, TMessage], None | Coroutine],
    ) -> None:
        """Register a handler for a particular message type."""
        self._incoming_handlers.setdefault(message_cls, []).append(callback)

    async def _handle_incoming_message(self, client_id: ClientId, message: Message) -> None:
        """Run handlers in registration order."""
        for callback in tuple(self._incoming_handlers.get(type(message), ())):
            await _run_callback(callback, client_id, message)

    def get_message_buffer(self) -> AsyncMessageBuffer:
        return self._message_buffer

    def queue_message(self, message: Message) -> bool:
        """Queue a message and report whether the connection is still open."""
        return self._message_buffer.push(message)

    def queue_message_or_raise(self, message: Message) -> None:
        """Queue a state message, or fail so callers never commit state no browser receives."""
        if not self.queue_message(message):
            raise RuntimeError("cannot queue a message on a closed connection")

    def queue_messages_or_raise(self, messages: Sequence[Message]) -> None:
        """Queue related state messages together, or fail as one operation."""
        if not self._message_buffer.push_many(messages):
            raise RuntimeError("cannot queue messages on a closed connection")

    def queue_reserved_file_message(self, message: Message, size: int) -> bool:
        """Queue a file part tied to capacity already reserved for it."""
        return self._message_buffer.push(message, file_bytes=size)

    def flush(self) -> None:
        """Send pending messages without the batching delay, not waiting for receipt."""
        self._message_buffer.flush()

    def atomic(self) -> ContextManager[None]:
        """Hold outgoing delivery, in order, until the outermost context exits: a timing
        constraint, since the result may span several windows, not a browser transaction."""
        return self._message_buffer.atomic()


class WebsockClientConnection(WebsockMessageHandler):
    """Handlers and outgoing queue of one connected client."""

    def __init__(
        self, client_id: ClientId, message_buffer: AsyncMessageBuffer, broadcast: AsyncMessageBuffer
    ) -> None:
        super().__init__(message_buffer)
        self.client_id = client_id
        self._broadcast_buffer = broadcast

    def view_page(self, page_id: str | None) -> None:
        """Record the page this browser shows, None while it shows none, sending
        its deferred messages at once."""
        self._broadcast_buffer.view_page(self.client_id, page_id)

    def viewed_page(self) -> str | None:
        """The page this browser last reported showing."""
        return self._broadcast_buffer.viewed_page(self.client_id)


class WebsockServer(WebsockMessageHandler):
    """Serve Leika's client, assets and WebSocket protocol on one port.

    Messages queued on the server are retained and sent to every client;
    ``on_connect`` and ``on_disconnect`` run for each client in order with
    its traffic. The latest queued message of each of ``page_message_types``
    is also written into the served client page, which applies them before
    its first render. The caller validates the arguments.
    """

    def __init__(
        self,
        host: str,
        port: int,
        *,
        on_connect: Callable[[WebsockClientConnection], Awaitable[None]],
        on_disconnect: Callable[[WebsockClientConnection], Awaitable[None]],
        index_html: Path | None = None,
        page_message_types: tuple[type[Message], ...] = (),
        verbose: bool = True,
        password: str | None = None,
        allowed_hosts: frozenset[str] = frozenset(),
        allow_embedding: bool = False,
    ) -> None:
        # The loop and the retained broadcast queue exist before the server
        # listens, so the application can queue its initial state first.
        self._background_event_loop: asyncio.AbstractEventLoop | None = asyncio.new_event_loop()
        self._broadcast_buffer = AsyncMessageBuffer(
            self._background_event_loop, persistent_messages=True
        )
        super().__init__(self._broadcast_buffer)
        self._host = host
        self._port = port
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        self._verbose = verbose
        self._http_policy = HttpRequestPolicy(host, allowed_hosts, allow_embedding=allow_embedding)
        self._http_asset_registry = HttpAssetRegistry()
        self._auth_guard = HttpPasswordGuard(password) if password is not None else None
        self._viser_proxy = ViserProxy(protected=password is not None)
        self._index_html = index_html
        self._page_message_types = page_message_types
        # Replaced whole under the lock, so a reader needs no lock.
        self._page_messages: dict[type[Message], Message] = {}
        self._page_messages_lock = threading.Lock()
        self._broadcast_frames = FrameEncoder(shared=True)
        self._client_buffers: dict[int, AsyncMessageBuffer] = {}
        self._client_buffers_lock = threading.Lock()
        self._stop_event: asyncio.Event | None = None
        self._stop_requested = threading.Event()
        self._server_thread: threading.Thread | None = None

    @override
    def queue_message(self, message: Message) -> bool:
        queued = super().queue_message(message)
        if queued:
            self._keep_page_messages((message,))
        return queued

    @override
    def queue_messages_or_raise(self, messages: Sequence[Message]) -> None:
        super().queue_messages_or_raise(messages)
        self._keep_page_messages(messages)

    def _keep_page_messages(self, messages: Sequence[Message]) -> None:
        kept = {type(m): m for m in messages if type(m) in self._page_message_types}
        if kept:
            with self._page_messages_lock:
                self._page_messages = {**self._page_messages, **kept}

    def _page_messages_json(self) -> bytes:
        """The page messages, in the order first queued, as a JSON array that is
        safe inside a ``<script>`` element."""
        messages = [msgspec.msgpack.decode(m.encode()) for m in self._page_messages.values()]
        return msgspec.json.encode(messages).replace(b"<", b"\\u003c")

    def trust_proxy_host(self, host: str) -> None:
        """Trust forwarded origin metadata only for one exact proxy hostname."""
        self._http_policy.trust_proxy_host(host)

    def register_http_asset(self, path: Path, *, pinned: bool = False) -> HttpAsset:
        """Serve an immutable snapshot of one file under its content hash."""
        return self._http_asset_registry.register(path, pinned=pinned)

    def start(self) -> None:
        """Start the one-shot server thread and wait until it is listening."""
        if self._server_thread is not None:
            raise RuntimeError("WebsockServer instances can only be started once.")
        startup: Future[None] = Future()

        def run_worker() -> None:
            try:
                self._background_worker(startup)
            except BaseException as error:
                if startup.done():
                    raise
                startup.set_exception(error)

        self._server_thread = threading.Thread(target=run_worker, daemon=True)
        self._server_thread.start()
        try:
            startup.result()
        except BaseException:
            self.signal_stop()
            self._server_thread.join(timeout=_SERVER_STOP_TIMEOUT_SECONDS)
            raise
        atexit.register(self.stop)

    def signal_stop(self) -> None:
        """Request shutdown without waiting for the server thread."""
        self._stop_requested.set()
        self._http_asset_registry.close()
        event_loop, stop_event = self._background_event_loop, self._stop_event
        if event_loop is not None and stop_event is not None:
            # The loop may already be closed during teardown.
            with contextlib.suppress(RuntimeError):
                event_loop.call_soon_threadsafe(stop_event.set)

    def stop(self) -> None:
        """Request shutdown and wait for the server thread to finish."""
        atexit.unregister(self.stop)
        self.signal_stop()
        server_thread = self._server_thread
        if server_thread is None:
            # Never started: release the loop created with the server.
            event_loop, self._background_event_loop = self._background_event_loop, None
            if event_loop is not None:
                self._broadcast_buffer.set_done()
                event_loop.close()
        elif threading.current_thread() is not server_thread:
            server_thread.join(timeout=_SERVER_STOP_TIMEOUT_SECONDS)
            if server_thread.is_alive():
                raise RuntimeError(
                    "Leika server thread did not stop within"
                    f" {_SERVER_STOP_TIMEOUT_SECONDS:g} seconds."
                )

    def _background_worker(self, startup: Future[None]) -> None:
        # A loop of its own keeps notebooks, which run theirs, working.
        event_loop = cast(asyncio.AbstractEventLoop, self._background_event_loop)
        asyncio.set_event_loop(event_loop)
        self._stop_event = asyncio.Event()
        # Checked after publishing the loop and event, so a concurrent
        # signal_stop() is never lost.
        if self._stop_requested.is_set():
            self._stop_event.set()
        try:
            event_loop.run_until_complete(self._serve(startup, self._stop_event))
            if self._verbose:
                _log("Server stopped")
        finally:
            self._broadcast_buffer.set_done()
            with self._client_buffers_lock:
                client_buffers = tuple(self._client_buffers.values())
            for client_buffer in client_buffers:
                client_buffer.set_done()
            try:
                event_loop.run_until_complete(self._viser_proxy.close())
                pending = asyncio.all_tasks(event_loop)
                for task in pending:
                    task.cancel()
                event_loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            finally:
                event_loop.close()
                asyncio.set_event_loop(None)
                self._background_event_loop = None
                self._incoming_handlers.clear()

    async def _serve(self, startup: Future[None], stop_event: asyncio.Event) -> None:
        """Listen until stopped, moving to the next port while one is taken."""
        client_ids = itertools.count()
        active_client_ids: set[ClientId] = set()
        http_handler = HttpRequestHandler(
            index_html=self._index_html,
            page_messages=self._page_messages_json,
            assets=self._http_asset_registry,
            policy=self._http_policy,
            auth_guard=self._auth_guard,
            viser_proxy=self._viser_proxy,
        )

        class Protocol(WebSocketServerProtocol):
            """Leika's HTTP and subprotocol hooks on the shared WebSockets API."""

            async def process_request(
                self, path: str, request_headers: Headers
            ) -> tuple[http.HTTPStatus, Headers, bytes] | None:
                response = await http_handler.response_for(Request(path, request_headers))
                if response is None:
                    return None
                status = http.HTTPStatus(response.status_code)
                return status, response.headers, bytes(response.body or b"")

            def write_http_response(
                self, status: http.HTTPStatus, headers: Headers, body: bytes | None = None
            ) -> None:
                # This covers ordinary HTTP, upgrades and upstream handshake errors.
                http_handler.prepare_headers(status, headers)
                super().write_http_response(status, headers, body)

            def process_subprotocol(
                self, headers: Headers, available_subprotocols: Sequence[Subprotocol] | None
            ) -> Subprotocol | None:
                prefix = "viser-v" if self.path.startswith(VISER_PROXY_PREFIX) else "leika-"
                for value in headers.get_all("Sec-WebSocket-Protocol"):
                    for protocol in parse_subprotocol(value):
                        if protocol.startswith(prefix):
                            return protocol
                return None

        async def handle(connection: WebSocketServerProtocol) -> None:
            if len(active_client_ids) >= _MAX_ACTIVE_CONNECTIONS:
                await connection.close(1013, "Server connection capacity reached")
                return
            client_id = ClientId(next(client_ids))
            active_client_ids.add(client_id)
            try:
                if connection.path.startswith(VISER_PROXY_PREFIX):
                    await self._viser_proxy.websocket(connection)
                else:
                    await self._serve_client(connection, client_id, active_client_ids, stop_event)
            finally:
                active_client_ids.discard(client_id)

        while True:
            try:
                async with websockets.legacy.server.serve(
                    handle,
                    self._host,
                    self._port,
                    create_protocol=Protocol,
                    logger=_WEBSOCKET_LOGGER,
                    # Bounds what browsers send. Uploads arrive in 512 KiB parts.
                    max_size=_INCOMING_MESSAGE_LIMIT_BYTES,
                    max_queue=_INCOMING_MESSAGE_QUEUE_LIMIT,
                    # Compression costs more time than it saves for these payloads.
                    compression=None,
                    # A browser answers a close at once; one behind a dropped
                    # tunnel or on a sleeping laptop never does, and would
                    # hold up stopping the server.
                    close_timeout=_CLOSE_TIMEOUT_SECONDS,
                ) as running_server:
                    ports = {socket.getsockname()[1] for socket in running_server.sockets}
                    if len(ports) != 1:
                        raise RuntimeError(
                            "host resolved to listeners with different ephemeral ports; "
                            "bind an IP literal when using port=0"
                        )
                    self._port = ports.pop()
                    startup.set_result(None)
                    await stop_event.wait()
                    await _cut_off_opening_connections(running_server)
                return
            except OSError as error:
                if error.errno != errno.EADDRINUSE or startup.done() or self._port in (0, 65535):
                    raise
                self._port += 1

    async def _serve_client(
        self,
        connection: WebSocketServerProtocol,
        client_id: ClientId,
        active_client_ids: set[ClientId],
        stop_event: asyncio.Event,
    ) -> None:
        # The subprotocol names the schema and version the page was built
        # from; a page that cannot read this server's messages is turned away.
        expected = f"leika-{protocol_fingerprint()}"
        if connection.subprotocol != expected:
            offered = (connection.subprotocol or "leika-unknown").removeprefix("leika-")
            reason = (
                f"Protocol mismatch: client {offered}, server {expected.removeprefix('leika-')}."
                " Restart the server or reload."
            )
            _log(
                f"Connection rejected. {reason} The page was built from different code than"
                " this process runs: restart the Python program if its code changed, or"
                " rebuild the client if the page is stale."
            )
            await connection.close(1002, reason[:123])
            return

        client_buffer = AsyncMessageBuffer(self._broadcast_buffer.event_loop, False)
        client = WebsockClientConnection(client_id, client_buffer, self._broadcast_buffer)
        # Register before connection callbacks can queue removals: this
        # client needs each one until its websocket has sent past it.
        self._broadcast_buffer.register_client(client_id)

        async def run_open_connection() -> None:
            await _run_callback(self._on_connect, client)
            if self._verbose:
                _log(
                    f"Connection opened ({client_id}, {len(active_client_ids)} total),"
                    f" {len(self._broadcast_buffer)} persistent messages"
                )

            async def handle_incoming(message: Message) -> None:
                # One connection is one ordered stream: await dispatch so
                # later messages cannot overtake earlier async handlers.
                await self._handle_incoming_message(client_id, message)
                await client._handle_incoming_message(client_id, message)

            await _run_connection_tasks(
                _message_producer(connection, client_buffer, client_id),
                _message_producer(
                    connection, self._broadcast_buffer, client_id, self._broadcast_frames
                ),
                _message_consumer(connection, handle_incoming),
            )

        try:
            with self._client_buffers_lock:
                self._client_buffers[client_id] = client_buffer
            # Peer close and server stop are siblings of the connection's
            # work, so neither waits for an otherwise-live connection. So is
            # the keepalive, which runs while connect callbacks do.
            await _run_connection_tasks(
                run_open_connection(),
                _keepalive(connection),
                connection.wait_closed(),
                stop_event.wait(),
            )
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            client_buffer.set_done()
            self._broadcast_buffer.unregister_client(client_id)
            with self._client_buffers_lock:
                self._client_buffers.pop(client_id, None)
            # Disconnect cleanup gets a turn, then is cancelled once shutdown
            # begins, so client registries are released before user code is.
            await _run_connection_tasks(
                _run_callback(self._on_disconnect, client), stop_event.wait()
            )
            if self._verbose:
                _log(f"Connection closed ({client_id}, {len(active_client_ids) - 1} total)")


async def _cut_off_opening_connections(
    running_server: websockets.legacy.server.WebSocketServer,
) -> None:
    """Stop accepting, and drop each connection still opening.

    Closing the server waits on every connection's opening handshake, which
    lasts up to its open timeout for one that is idle, as a browser's spare
    preconnected socket is, or that awaits a silent Viser backend.
    """
    running_server.server.close()
    # Before Python 3.11, a connection just accepted registers a turn later.
    await asyncio.sleep(0)
    opening = [c for c in running_server.websockets if c.state is State.CONNECTING]
    for connection in opening:
        connection.transport.abort()
    # Cancelled until done: a library can absorb one cancellation, as AnyIO's
    # connect, which a Viser request awaits, does when it lands just as the
    # connection is made.
    while handlers := [c.handler_task for c in opening if not c.handler_task.done()]:
        for handler in handlers:
            handler.cancel()
        await asyncio.wait(handlers, timeout=0.1)


def _log(text: str) -> None:
    print(f"(leika) {text}")


async def _run_connection_tasks(*awaitables: Awaitable[object]) -> None:
    """Run a connection's tasks until one exits, then retire every sibling."""
    tasks = tuple(asyncio.ensure_future(awaitable) for awaitable in awaitables)
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        # In declaration order, so simultaneous failures report deterministically.
        for task in tasks:
            if task in done:
                task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _message_producer(
    websocket: WebSocketServerProtocol,
    buffer: AsyncMessageBuffer,
    client_id: int,
    frames: FrameEncoder | None = None,
) -> None:
    """Send one buffer's windows to one client until either closes.

    After each send the producer awaits the peer's pong, since send() may only
    fill a socket buffer; updates keep coalescing meanwhile, so a slow link
    gets fewer, newer frames and holds back no one. A replay is sent whole
    whatever the link, so its windows follow each other without a round trip
    between them. An idle producer holds neither its last window nor, unless
    ``frames`` is shared, that window's frame.
    """
    frames = frames or FrameEncoder(shared=False)
    async with contextlib.aclosing(buffer.window_generator(client_id)) as windows:
        async for window in windows:
            try:
                await websocket.send(frames.frame(window.messages))
                if not window.replaying:
                    await (await websocket.ping())
                buffer.mark_messages_sent(client_id, window.last_message_id)
            finally:
                if window.file_parts:
                    buffer.release_file_bytes(window.file_bytes, window.file_parts)
            del window


class FrameEncoder:
    """Frame windows: the decompressed size as a little-endian uint64, then zstd
    of the MessagePack array of the already-encoded messages.

    A shared encoder keeps its last frame and reuses it for a window of the
    very same queued messages, so a broadcast window that every caught-up
    client is sent is compressed once, not once per client.
    """

    def __init__(self, *, shared: bool) -> None:
        self._compressor = zstandard.ZstdCompressor(level=1)
        self._shared = shared
        self._last: tuple[tuple[QueuedMessage, ...], bytes] | None = None

    def frame(self, messages: tuple[QueuedMessage, ...]) -> bytes:
        last = self._last
        if (
            last is not None
            and len(last[0]) == len(messages)
            and all(map(operator.is_, last[0], messages))
        ):
            return last[1]
        payload = msgspec.msgpack.encode([msgspec.Raw(m.data) for m in messages])
        frame = len(payload).to_bytes(8, "little") + self._compressor.compress(payload)
        if self._shared:
            self._last = (messages, frame)
        return frame


_KEEPALIVE_FRAME = FrameEncoder(shared=False).frame(())


async def _keepalive(websocket: WebSocketServerProtocol) -> None:
    """Send an empty frame every keepalive interval until the connection closes.

    It goes straight to the socket, outside the buffers' windows and the
    handlers' order, so neither a long callback nor a producer awaiting its
    pong holds it back; only frames already on the link go first.
    """
    while True:
        await asyncio.sleep(_KEEPALIVE_INTERVAL_SECONDS)
        await websocket.send(_KEEPALIVE_FRAME)


async def _message_consumer(
    websocket: WebSocketServerProtocol, handle_message: Callable[[Message], Awaitable[None]]
) -> None:
    """Receive and fully dispatch each valid incoming message in wire order."""
    while True:
        raw = await websocket.recv()
        if not isinstance(raw, bytes):
            await websocket.close(1003, "Binary protocol messages are required.")
            return
        try:
            message = decode_message(raw)
        except Exception:
            # Malformed input closes only its own connection.
            await websocket.close(1007, "Invalid protocol message.")
            return
        await handle_message(message)
