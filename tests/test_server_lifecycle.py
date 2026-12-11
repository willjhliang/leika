from __future__ import annotations

import asyncio
import errno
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
from leika._transport._websocket import ClientId, WebsockServer

from .serving import wait_for, websock_server, ws_connect


def _local_server(**kwargs: Any) -> leika.Server:
    return leika.Server(host="127.0.0.1", port=0, verbose=False, **kwargs)


@pytest.mark.parametrize("interruption_type", [KeyboardInterrupt, SystemExit])
def test_start_interruption_is_signalled_and_never_waits_without_a_bound(
    monkeypatch: pytest.MonkeyPatch,
    interruption_type: type[BaseException],
) -> None:
    worker_started = threading.Event()
    release_worker = threading.Event()

    class InterruptingFuture(Future):
        def result(self, timeout: float | None = None) -> Any:
            assert worker_started.wait(1.0)
            raise interruption_type()

    server = websock_server()

    def stubborn_worker(_: Future[None]) -> None:
        worker_started.set()
        release_worker.wait()

    monkeypatch.setattr(websocket_impl, "Future", InterruptingFuture)
    monkeypatch.setattr(websocket_impl, "_SERVER_STOP_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(server, "_background_worker", stubborn_worker)

    try:
        with pytest.raises(interruption_type):
            server.start()

        # The worker deliberately ignores the signal. Returning while it is
        # still alive proves the caller was not trapped in an unbounded join.
        assert server._stop_requested.is_set()
        assert server._server_thread is not None
        assert server._server_thread.is_alive()
    finally:
        release_worker.set()
        if server._server_thread is not None:
            server._server_thread.join(timeout=1.0)

    assert server._server_thread is not None
    assert not server._server_thread.is_alive()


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

    monkeypatch.setattr(
        websocket_impl.websockets.legacy.server,
        "serve",
        lambda *args, **kwargs: FailingServeContext(),
    )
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

    assert not worker.is_alive()
    assert failures == [failure]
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

    if caller == "event loop":

        async def connected(_: ClientHandle) -> None:
            stop()

    else:

        def connected(_: ClientHandle) -> Any:
            return external.submit(stop) if caller == "returned future" else stop()

    server.on_client_connect(connected)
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
        async def finish() -> None:
            await asyncio.sleep(0)
            calls.append("returned")

        return finish()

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


class _RichStr(str):
    pass


@pytest.mark.parametrize(
    "kwargs",
    [
        {"host": ""},
        {"host": " "},
        {"host": "bad_host"},
        {"port": -1},
        {"port": 65_536},
        {"port": True},
        {"workspace_id": ""},
        {"workspace_id": True},
        {"host": _RichStr("127.0.0.1")},
        {"label": 1},
        {"password": 1},
        {"password": ""},
        {"password": _RichStr("secret")},
        {"share": 1},
        {"verbose": 1},
        {"allow_embedding": 1},
        {"allowed_hosts": ["bad_host"]},
    ],
)
def test_invalid_high_level_constructor_inputs_fail_before_build_or_workers(
    monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, Any]
) -> None:
    built = False

    def build() -> None:
        nonlocal built
        built = True

    monkeypatch.setattr(leika._client_autobuild, "ensure_client_is_built", build)
    with pytest.raises((TypeError, ValueError)):
        leika.Server(**kwargs)
    assert not built


@pytest.mark.parametrize(
    ("workspace_id", "error"),
    [
        ("😀" * 512, None),  # Exactly the browser's 1024 UTF-16 units.
        ("😀" * 512 + "x", "1024 UTF-16"),
        ("bad\ud800", "surrogate"),
        ("__proto__", "reserved browser"),
        ("prototype", "reserved browser"),
        ("constructor", "reserved browser"),
    ],
)
def test_workspace_id_follows_the_browser_layout_id_rules(
    workspace_id: str, error: str | None
) -> None:
    if error is None:
        with _local_server(workspace_id=workspace_id) as server:
            assert server.workspace_id == workspace_id
    else:
        with pytest.raises(ValueError, match=error):
            _local_server(workspace_id=workspace_id)


def test_client_build_failure_occurs_before_executor_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failure = RuntimeError("client build failed")
    allocated = False

    def fail_build() -> None:
        raise failure

    class ForbiddenExecutor:
        def __init__(self, max_workers: int) -> None:
            del max_workers
            nonlocal allocated
            allocated = True

    monkeypatch.setattr(leika._client_autobuild, "ensure_client_is_built", fail_build)
    monkeypatch.setattr(server_impl, "ThreadPoolExecutor", ForbiddenExecutor)
    with pytest.raises(RuntimeError, match="client build failed") as captured:
        _local_server()
    assert captured.value is failure
    assert not allocated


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
    (server,) = servers
    assert server._server_thread is None and server._background_event_loop is None
    (executor,) = executors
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
    assert captured.value is failure
    assert attempts == [port]
    assert server._server_thread is not None
    assert not server._server_thread.is_alive()
    assert server._background_event_loop is None


def test_localhost_ephemeral_multi_bind_fails_with_actionable_guidance() -> None:
    server = websock_server(host="localhost")
    try:
        server.start()
    except RuntimeError as error:
        assert "bind an IP literal" in str(error)
        assert server._server_thread is not None
        assert not server._server_thread.is_alive()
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
    server = leika.Server.__new__(leika.Server)
    server.host = host
    server.port = 8080
    assert server.url == expected


def test_server_asset_registration_requires_a_path(server: leika.Server) -> None:
    with pytest.raises(TypeError, match="pathlib.Path"):
        server.register_http_asset("asset.png")  # type: ignore[arg-type]


def test_show_requires_and_honors_embedding_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ipython = types.ModuleType("IPython")

    def get_ipython() -> object:
        return object()

    ipython.get_ipython = get_ipython  # type: ignore[attr-defined]
    display_module = types.ModuleType("IPython.display")
    shown: list[Any] = []
    display_module.IFrame = lambda url, width, height: (url, width, height)  # type: ignore[attr-defined]
    display_module.display = shown.append  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "IPython", ipython)
    monkeypatch.setitem(sys.modules, "IPython.display", display_module)

    server = leika.Server.__new__(leika.Server)
    server.host = "127.0.0.1"
    server.port = 8080
    server.allow_embedding = False
    with pytest.raises(RuntimeError, match="allow_embedding=True"):
        server.show()
    server.allow_embedding = True
    for height in (0, -1, True, 1.5, "600"):
        with pytest.raises(ValueError, match="positive integer"):
            server.show(height=height)  # type: ignore[arg-type]
    frame = server.show(height=420)
    assert frame == ("http://127.0.0.1:8080", "100%", 420)
    assert shown == [frame]


def test_immediate_connect_callback_skips_a_disconnected_snapshot(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    client_id = ClientId(99)
    stale = SimpleNamespace(client_id=client_id)
    with server._client_lock:
        server._connected_clients[client_id] = stale  # type: ignore[assignment]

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

    assert server._share_tunnel is None
    assert server._thread_executor._shutdown
    server_thread = server._websock_server._server_thread
    assert server_thread is not None and not server_thread.is_alive()
    server.stop()
