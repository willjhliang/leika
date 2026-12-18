from __future__ import annotations

import asyncio
import base64
import errno
import os
import socket
import sys
import threading
import time
import types
from concurrent.futures import Future, ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, Callable

import pytest

import leika
import leika._client_autobuild
import leika._pages as pages_impl
import leika._server as server_impl
import leika._transport._websocket as websocket_impl
from leika._client_handle import ClientHandle
from leika._transport._message_buffer import AsyncMessageBuffer
from leika._transport._websocket import ClientId, WebsockClientConnection, WebsockServer

from .serving import PROTOCOL, wait_for, websock_server, ws_connect


def _local_server() -> leika.Server:
    return leika.Server(host="127.0.0.1", port=0, verbose=False)


def _unstarted_server(host: str, **attributes: Any) -> leika.Server:
    """A server's public surface on port 8080, without serving anything."""
    server = leika.Server.__new__(leika.Server)
    server._host, server._port = host, 8080
    for name, value in attributes.items():
        setattr(server, f"_{name}", value)
    return server


def _assert_worker_gone(server: WebsockServer) -> None:
    assert server._server_thread is not None and not server._server_thread.is_alive()
    assert server._background_event_loop is None


@pytest.mark.parametrize("interruption_type", [KeyboardInterrupt, SystemExit])
def test_start_interruption_is_signaled_and_never_waits_without_a_bound(
    monkeypatch: pytest.MonkeyPatch, interruption_type: type[BaseException]
) -> None:
    worker_started, release_worker = threading.Event(), threading.Event()

    class InterruptingFuture(Future):
        def result(self, timeout: float | None = None) -> Any:
            assert worker_started.wait(1.0)
            raise interruption_type()

    def stubborn_worker(_: Future[None]) -> None:
        worker_started.set()
        release_worker.wait()

    server = websock_server()
    monkeypatch.setattr(websocket_impl, "Future", InterruptingFuture)
    monkeypatch.setattr(websocket_impl, "_SERVER_STOP_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(server, "_background_worker", stubborn_worker)
    try:
        with pytest.raises(interruption_type):
            server.start()
        # The worker deliberately ignores the signal. Returning while it is
        # still alive proves the caller was not trapped in an unbounded join.
        assert server._stop_requested.is_set()
        assert server._server_thread is not None and server._server_thread.is_alive()
    finally:
        release_worker.set()
        if (thread := server._server_thread) is not None:
            thread.join(timeout=1.0)
    assert thread is not None and not thread.is_alive()


def test_post_ready_oserror_escapes_and_closes_the_worker_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loops: list[asyncio.AbstractEventLoop] = []
    failure = OSError(errno.EADDRINUSE, "ready server failed during shutdown")

    class FailingServeContext:
        async def __aenter__(self) -> Any:
            loops.append(asyncio.get_running_loop())
            socket = SimpleNamespace(getsockname=lambda: ("127.0.0.1", 43210))
            return SimpleNamespace(sockets=[socket])

        async def __aexit__(self, *_: Any) -> None:
            raise failure

    serve = lambda *args, **kwargs: FailingServeContext()  # noqa: E731
    monkeypatch.setattr(websocket_impl.websockets.legacy.server, "serve", serve)
    server = websock_server()
    startup: Future[None] = Future()
    failures: list[BaseException] = []

    def run_worker() -> None:
        try:
            server._background_worker(startup)
        except BaseException as error:
            failures.append(error)

    worker = threading.Thread(target=run_worker)
    worker.start()
    startup.result(timeout=1.0)
    server.signal_stop()
    worker.join(timeout=1.0)
    assert not worker.is_alive() and failures == [failure]
    assert len(loops) == 1 and loops[0].is_closed()
    assert server._background_event_loop is None


@pytest.mark.parametrize("caller", ["event loop", "callback", "returned future"])
def test_stop_from_server_contexts_returns_promptly_and_finishes_teardown(
    caller: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # Stopping waits for the server thread, which must never be the waiter's
    # own thread or the thread the waiter's completion is awaited on.
    server = _local_server()
    external = ThreadPoolExecutor(max_workers=1)
    results: list[BaseException | float] = []

    def stop() -> None:
        started = time.monotonic()
        try:
            server.stop()
        except BaseException as error:
            results.append(error)
        else:
            results.append(time.monotonic() - started)

    async def on_loop(_: ClientHandle) -> None:
        stop()

    def in_callback(_: ClientHandle) -> Any:
        return external.submit(stop) if caller == "returned future" else stop()

    server.on_client_connect(on_loop if caller == "event loop" else in_callback)
    server.on_client_disconnect(lambda _: None)
    try:
        with ws_connect(f"ws://127.0.0.1:{server.port}"):
            wait_for(lambda: bool(results))
    finally:
        server.stop()
        external.shutdown()
    (elapsed,) = results
    assert isinstance(elapsed, float) and elapsed < 1.0
    server_thread = server._websock_server._server_thread
    assert server_thread is not None
    server_thread.join(timeout=2.0)
    assert not server_thread.is_alive() and server._thread_executor._shutdown
    # Disconnect teardown submitted its callbacks before the pool shut down.
    assert "cannot schedule new futures" not in capsys.readouterr().err


def test_stop_cuts_off_a_viewer_that_went_silent() -> None:
    """A viewer whose link went silent, as a dropped tunnel or a sleeping
    laptop leaves it, never answers the server's close: stopping waits for it
    only briefly, then drops it."""
    server = _local_server()
    with socket.create_connection(("127.0.0.1", server.port)) as silent:
        key = base64.b64encode(os.urandom(16)).decode()
        silent.sendall(
            f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: {PROTOCOL}\r\n\r\n".encode()
        )
        assert silent.recv(4096).startswith(b"HTTP/1.1 101")
        wait_for(lambda: len(server.clients) == 1)
        # It reads nothing more and answers nothing, as a frozen link would.
        started = time.monotonic()
        server.stop()
        assert time.monotonic() - started < 2.0


def test_stop_drops_a_connection_that_never_sends_a_request() -> None:
    """A browser opens spare connections ahead of need and may send nothing on
    them: stopping does not wait out their opening handshake."""
    server = _local_server()
    with socket.create_connection(("127.0.0.1", server.port)):
        time.sleep(0.2)  # Accepted, and waiting for a request.
        started = time.monotonic()
        server.stop()
        assert time.monotonic() - started < 2.0


def test_client_callbacks_of_every_kind_run_in_order_despite_failures(
    server: leika.Server, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[str] = []

    async def fail(_: ClientHandle) -> None:
        raise RuntimeError("callback failed")

    class AsyncRecorder:
        def __init__(self, name: str) -> None:
            self.name = name

        async def __call__(self, _: ClientHandle) -> None:
            await asyncio.sleep(0)
            calls.append(self.name)

    def returning_coroutine(_: ClientHandle) -> Any:
        return AsyncRecorder("returned")(_)

    server.on_client_connect(fail)
    server.on_client_connect(AsyncRecorder("connect"))
    server.on_client_disconnect(fail)
    server.on_client_disconnect(AsyncRecorder("disconnect"))
    with ws_connect(f"ws://127.0.0.1:{server.port}"):
        wait_for(lambda: calls == ["connect"])
        # Registered later, it still runs for the client already connected.
        server.on_client_connect(returning_coroutine)
        wait_for(lambda: calls == ["connect", "returned"])
    wait_for(lambda: calls == ["connect", "returned", "disconnect"])
    assert capsys.readouterr().err.count("RuntimeError: callback failed") == 2


def test_immediate_connect_callback_skips_a_disconnected_snapshot(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    client_id = ClientId(99)
    with server._client_lock:
        server._connected_clients[client_id] = SimpleNamespace(client_id=client_id)  # type: ignore[assignment]
    scheduled: list[Any] = []

    def capture(coroutine: Any, _: Any) -> Future[Any]:
        scheduled.append(coroutine)
        completed: Future[Any] = Future()
        completed.set_result(None)
        return completed

    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", capture)
    seen: list[Any] = []
    server.on_client_connect(seen.append)
    assert len(scheduled) == 1
    with server._client_lock:
        server._connected_clients.pop(client_id)
    asyncio.run(scheduled[0])
    assert seen == []


def test_client_handle_gui_uses_the_connection_loop(server: leika.Server) -> None:
    loop = asyncio.new_event_loop()
    try:
        local, shared = (
            AsyncMessageBuffer(loop, persistent_messages=kept) for kept in (False, True)
        )
        client = ClientHandle(WebsockClientConnection(ClientId(1), local, shared), server)
        assert client.gui._event_loop is loop and loop is not server._event_loop
    finally:
        loop.close()


class _RichStr(str):
    pass


def test_sleep_forever_returns_on_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(server_impl.time, "sleep", interrupt)
    _unstarted_server("127.0.0.1").sleep_forever()


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        *(({"host": host}, None) for host in ("", " ", "bad_host", _RichStr("127.0.0.1"))),
        *(({"port": port}, None) for port in (-1, 65_536, True)),
        *(({"password": value}, None) for value in (1, "", _RichStr("secret"))),
        *(({flag: 1}, None) for flag in ("share", "verbose", "allow_embedding")),
        ({"label": 1}, None),
        ({"allowed_hosts": ["bad_host"]}, None),
        ({"workspace_id": "constructor"}, "reserved browser"),
    ],
)
def test_invalid_constructor_inputs_fail_before_build_or_workers(
    monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, Any], match: str | None
) -> None:
    built: list[bool] = []
    monkeypatch.setattr(
        leika._client_autobuild, "ensure_client_is_built", lambda: built.append(True)
    )
    with pytest.raises((TypeError, ValueError), match=match):
        leika.Server(**kwargs)
    assert not built


def test_client_build_failure_occurs_before_executor_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failure = RuntimeError("client build failed")
    allocated: list[object] = []

    def fail_build() -> None:
        raise failure

    monkeypatch.setattr(leika._client_autobuild, "ensure_client_is_built", fail_build)
    monkeypatch.setattr(server_impl, "ThreadPoolExecutor", lambda **kw: allocated.append(kw))
    with pytest.raises(RuntimeError, match="client build failed") as captured:
        _local_server()
    assert captured.value is failure and not allocated


def _fail_panes(*_: Any) -> None:
    raise RuntimeError("pane construction failed")


@pytest.mark.parametrize(
    ("fail", "error"),
    [
        pytest.param(
            lambda patch: patch.setattr(pages_impl, "Panes", _fail_panes),
            "pane construction failed",
            id="panes",
        ),
        pytest.param(
            lambda patch: patch.setattr(WebsockServer, "queue_message", lambda *_: False),
            "closed connection",
            id="publication",
        ),
    ],
)
def test_constructor_failure_releases_everything_and_is_the_error_reported(
    monkeypatch: pytest.MonkeyPatch, fail: Callable[[pytest.MonkeyPatch], None], error: str
) -> None:
    servers: list[WebsockServer] = []
    executors: list[ThreadPoolExecutor] = []

    class FailingStopServer(WebsockServer):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            servers.append(self)

        def stop(self) -> None:
            super().stop()
            raise RuntimeError("secondary cleanup failure")

    class RecordingExecutor(ThreadPoolExecutor):
        def __init__(self, max_workers: int) -> None:
            super().__init__(max_workers)
            executors.append(self)

    monkeypatch.setattr(server_impl, "WebsockServer", FailingStopServer)
    monkeypatch.setattr(server_impl, "ThreadPoolExecutor", RecordingExecutor)
    fail(monkeypatch)
    # The secondary cleanup failure must not mask the constructor's own.
    with pytest.raises(RuntimeError, match=error):
        _local_server()
    # The workspace is built before the server listens, so it never started.
    ((server,), (executor,)) = (servers, executors)
    assert server._server_thread is None and server._background_event_loop is None
    assert executor._shutdown


def test_quiet_low_level_server_is_one_shot(capsys: pytest.CaptureFixture[str]) -> None:
    server = websock_server()
    server.start()
    try:
        with pytest.raises(RuntimeError, match="only be started once"):
            server.start()
    finally:
        server.stop()
    with pytest.raises(RuntimeError, match="only be started once"):
        server.start()
    assert "Server stopped" not in capsys.readouterr().out


def test_requested_occupied_ports_are_skipped_and_reported() -> None:
    with _local_server() as first:
        with leika.Server(host="127.0.0.1", port=first.port, verbose=False) as second:
            with leika.Server(host="127.0.0.1", port=first.port, verbose=False) as third:
                assert first.port < second.port < third.port
                assert third.url == f"http://127.0.0.1:{third.port}"
                with ws_connect(third.url.replace("http:", "ws:")):
                    pass


@pytest.mark.parametrize(
    ("port", "error_number"),
    [(8080, errno.EACCES), (65535, errno.EADDRINUSE), (0, errno.EADDRINUSE)],
)
def test_non_retryable_bind_errors_stop_without_scanning(
    monkeypatch: pytest.MonkeyPatch, port: int, error_number: int
) -> None:
    attempts = []
    failure = OSError(error_number, "cannot bind")

    def fail_bind(handler: Any, host: str, requested_port: int, **kwargs: Any) -> Any:
        attempts.append(requested_port)
        raise failure

    monkeypatch.setattr(websocket_impl.websockets.legacy.server, "serve", fail_bind)
    server = websock_server(port=port)
    with pytest.raises(OSError) as captured:
        server.start()
    assert captured.value is failure and attempts == [port]
    _assert_worker_gone(server)


def test_localhost_ephemeral_multi_bind_fails_with_actionable_guidance() -> None:
    server = websock_server(host="localhost")
    try:
        server.start()
    except RuntimeError as error:
        assert "bind an IP literal" in str(error)
        assert server._server_thread is not None and not server._server_thread.is_alive()
    else:
        # Platforms that resolve localhost to one listener don't need the
        # multi-bind guard; the selected port is a real bound port.
        assert server._port > 0
        server.stop()


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("::1", "http://[::1]:8080"),
        ("fe80::1%eth0", "http://[fe80::1%25eth0]:8080"),
        ("::", "http://localhost:8080"),
    ],
)
def test_public_url_formats_ipv6_authorities(host: str, expected: str) -> None:
    assert _unstarted_server(host).url == expected


def test_server_asset_registration_requires_a_path(server: leika.Server) -> None:
    with pytest.raises(TypeError, match="pathlib.Path"):
        server.register_http_asset("asset.png")  # type: ignore[arg-type]


def test_show_requires_and_honors_embedding_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[Any] = []
    ipython = types.ModuleType("IPython")
    ipython.get_ipython = object  # type: ignore[attr-defined]
    display = types.ModuleType("IPython.display")
    display.IFrame = lambda url, width, height: (url, width, height)  # type: ignore[attr-defined]
    display.display = shown.append  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "IPython", ipython)
    monkeypatch.setitem(sys.modules, "IPython.display", display)

    with pytest.raises(RuntimeError, match="allow_embedding=True"):
        _unstarted_server("127.0.0.1", allow_embedding=False).show()
    server = _unstarted_server("127.0.0.1", allow_embedding=True)
    for height in (0, -1, True, 1.5, "600"):
        with pytest.raises(ValueError, match="positive integer"):
            server.show(height=height)  # type: ignore[arg-type]
    frame = server.show(height=420)
    assert frame == ("http://127.0.0.1:8080", "100%", 420) and shown == [frame]


def test_tunnel_close_failure_does_not_skip_owned_shutdown_cleanup() -> None:
    server = _local_server()
    server.on_client_connect(lambda _: None)
    server.on_client_disconnect(lambda _: None)

    class FailingTunnel:
        url = "https://example.invalid"

        def close(self) -> None:
            raise OSError("tunnel close failed")

    server._share_tunnel = FailingTunnel()  # type: ignore[assignment]
    with pytest.raises(OSError, match="tunnel close failed"):
        server.stop()
    assert server._share_tunnel is None and server._thread_executor._shutdown
    server_thread = server._websock_server._server_thread
    assert server_thread is not None and not server_thread.is_alive()
    server.stop()
