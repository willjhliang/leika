"""Helpers for the transport tests: servers, HTTP and WebSocket clients, async bodies."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import http.client
import time
from collections.abc import Callable, Coroutine, Iterator
from typing import Any

from websockets.sync.client import ClientConnection, connect
from websockets.typing import Subprotocol

from leika._transport._typescript import protocol_fingerprint
from leika._transport._websocket import WebsockClientConnection, WebsockServer

PROTOCOL = Subprotocol(f"leika-{protocol_fingerprint()}")


def http_get(
    port: int, path: str, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], bytes]:
    """GET ``path`` from localhost: the status, lowercased headers and body."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        names = {key.lower(): value for key, value in response.getheaders()}
        return response.status, names, response.read()
    finally:
        connection.close()


async def _ignore(_: WebsockClientConnection) -> None:
    pass


def websock_server(host: str = "127.0.0.1", port: int = 0, **kwargs: Any) -> WebsockServer:
    """An unstarted, quiet server, on an ephemeral localhost port by default."""
    kwargs.setdefault("on_connect", _ignore)
    kwargs.setdefault("on_disconnect", _ignore)
    return WebsockServer(host, port, verbose=False, **kwargs)


@contextlib.contextmanager
def serving(**kwargs: Any) -> Iterator[WebsockServer]:
    """A started :func:`websock_server`, stopped on exit."""
    server = websock_server(**kwargs)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def ws_connect(url: str, *subprotocols: str, **kwargs: Any) -> ClientConnection:
    """Connect offering Leika's subprotocol, or the given ones ("" offers none)."""
    offered = [Subprotocol(value) for value in subprotocols or (PROTOCOL,) if value]
    return connect(url, subprotocols=offered or None, open_timeout=2, **kwargs)


def wait_for(predicate: Callable[[], bool], timeout: float = 2.0) -> None:
    """Poll until ``predicate`` holds, evaluating it once per attempt."""
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached in time"
        time.sleep(0.01)


def run_async(test: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    """Run an ``async def`` test in a fresh event loop; fixtures pass through."""

    @functools.wraps(test)
    def run(*args: Any, **kwargs: Any) -> None:
        asyncio.run(test(*args, **kwargs))

    return run
