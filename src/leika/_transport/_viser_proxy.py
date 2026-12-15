"""Server-owned, same-origin transport for explicitly registered local Viser panes.

Host/Origin checks and the password guard run before this router. Browser
requests never choose an upstream: only Python pane declarations register one.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import http
import importlib
import re
import threading
import uuid
from typing import TYPE_CHECKING
from urllib.parse import unquote

import msgspec
from websockets import Headers
from websockets.exceptions import ConnectionClosed, InvalidHandshake
from websockets.http11 import Request, Response
from websockets.legacy.client import WebSocketClientProtocol, connect
from websockets.legacy.server import WebSocketServerProtocol

from ._http_security import _canonical_hostname, _is_loopback_host, response, url_host

if TYPE_CHECKING:
    import httpcore

VISER_PROXY_PREFIX = "/_leika/viser/"
# The root slash of a quoted bundle URL or of any root-absolute CSS url().
# Led by the slash, so the scan skips ahead to slashes instead of testing
# every byte: Viser's single-file page is 800 KB of encoded bundle.
_ROOT_ASSET_URL = re.compile(
    rb"""/(?:(?<=["']/)(?=assets/|logo\.svg|manifest\.json)|(?<=url\(/)(?!/))"""
)
_TEXT_TYPES = ("text/html", "text/css", "application/javascript", "text/javascript")
# Only representation headers cross the boundary: never cookies, redirects,
# CORS grants or the backend's security policies.
_RESPONSE_HEADERS = ("Content-Type", "Content-Encoding", "ETag", "Content-Range", "Accept-Ranges")
# Viser's hidden Share button still has a remote handler: never let an embedded
# client expose its backend through an independent, unauthenticated tunnel.
_SHARE_MESSAGES = ("ShareUrlRequest", "ShareUrlDisconnect")
# Loopback Viser listeners a wildcard bind stands for; unprotected servers only.
_WILDCARD_BINDS = {"0.0.0.0": "127.0.0.1", "::": "::1"}


def _sent_once(headers: Headers, names: tuple[str, ...]) -> dict[str, str]:
    """Those of ``names`` that ``headers`` carries exactly once."""
    return {name: values[0] for name in names if len(values := headers.get_all(name)) == 1}


def _rebase_assets(payload: bytes, prefix: str) -> bytes:
    """Scope Viser's older Vite bundles to their pane, including worker and font URLs."""
    replacement = prefix.encode("ascii")
    return _ROOT_ASSET_URL.sub(lambda _: replacement, payload)


class _LoopbackConnect(connect):
    """Never follow a backend redirect beyond its registered endpoint.

    The legacy client supports the entire declared WebSockets range and never
    reads proxy settings from the environment.
    """

    def handle_redirect(self, uri: str) -> None:
        raise InvalidHandshake("Embedded Viser redirects are not allowed")


@dataclasses.dataclass(eq=False)
class ViserEndpoint:
    path: str
    host: str
    port: int
    connections: set[WebSocketServerProtocol] = dataclasses.field(default_factory=set)

    def url(self, scheme: str, path: str) -> str:
        return f"{scheme}://{url_host(self.host)}:{self.port}{path}"


class ViserProxy:
    def __init__(self, *, protected: bool) -> None:
        self._protected = protected
        self._lock = threading.Lock()
        self._endpoints: dict[str, ViserEndpoint] = {}
        self._session: httpcore.AsyncConnectionPool | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def register(self, host: str, port: int) -> str:
        canonical = _canonical_hostname(host) if isinstance(host, str) else None
        # A protected Leika cannot protect a Viser listener exposed separately
        # on the LAN. Require callers to bind it to loopback before embedding.
        if canonical is None or not (
            _is_loopback_host(canonical) or (not self._protected and canonical in _WILDCARD_BINDS)
        ):
            raise ValueError('Embedded Viser must bind to loopback; use host="127.0.0.1".')
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Embedded Viser must report a concrete valid port.")
        # httpcore takes about a second to import and only a Viser pane needs
        # it: load it here, in the caller's thread, never on the event loop.
        importlib.import_module("httpcore")
        path = VISER_PROXY_PREFIX + uuid.uuid4().hex + "/"
        with self._lock:
            self._endpoints[path] = ViserEndpoint(
                path, _WILDCARD_BINDS.get(canonical, canonical), port
            )
        return path

    def unregister(self, path: str | None) -> None:
        with self._lock:
            endpoint = self._endpoints.pop(path, None) if path is not None else None
            connections = tuple(endpoint.connections) if endpoint is not None else ()
            loop = self._loop
        if loop is not None and not loop.is_closed():
            for connection in connections:
                closing = connection.close(1001, "Viser pane removed or repointed")
                asyncio.run_coroutine_threadsafe(closing, loop)

    def match(self, path: str) -> tuple[ViserEndpoint, str] | None:
        raw_path, separator, query = path.partition("?")
        if not raw_path.startswith(VISER_PROXY_PREFIX):
            return None
        token, _, suffix = raw_path.removeprefix(VISER_PROXY_PREFIX).partition("/")
        decoded = unquote(suffix)
        if (
            "\\" in decoded
            or ".." in decoded.split("/")
            or any(ord(c) < 32 or ord(c) == 127 for c in decoded)
        ):
            return None
        with self._lock:
            endpoint = self._endpoints.get(VISER_PROXY_PREFIX + token + "/")
        return None if endpoint is None else (endpoint, "/" + suffix + separator + query)

    async def http_response(self, request: Request, endpoint: ViserEndpoint, path: str) -> Response:
        """Fetch ``path`` from a matched endpoint for ``request``."""
        import httpcore

        if self._session is None:
            self._loop = asyncio.get_running_loop()
            # A raw HTTP transport has no cookies, redirect handling,
            # decompression, environment proxies or ambient credentials.
            self._session = httpcore.AsyncConnectionPool(max_connections=16)
        # Text assets may need their root URLs rebased: fetch them whole and
        # unencoded, never as compressed data or partial ranges.
        asset_path = path.partition("?")[0]
        rebase = asset_path == "/" or asset_path.endswith((".html", ".js", ".css"))
        if rebase:
            headers = {**_sent_once(request.headers, ("Accept",)), "Accept-Encoding": "identity"}
        else:
            forwarded = ("Accept", "Accept-Encoding", "If-None-Match", "Range")
            headers = _sent_once(request.headers, forwarded)
        try:
            async with self._session.stream(
                "GET",
                endpoint.url("http", path),
                headers=list(headers.items()),
                extensions={"timeout": {"connect": 5, "read": 15, "write": 15, "pool": 5}},
            ) as upstream:
                payload = b"".join([chunk async for chunk in upstream.aiter_stream()])
        except (httpcore.NetworkError, httpcore.ProtocolError, httpcore.TimeoutException):
            return response(http.HTTPStatus.BAD_GATEWAY)
        upstream_headers = Headers(
            (name.decode("ascii"), value.decode("latin-1")) for name, value in upstream.headers
        )
        outgoing = _sent_once(upstream_headers, _RESPONSE_HEADERS)
        outgoing["Content-Security-Policy"] = "frame-ancestors 'self'"
        # Revalidated, so an iframe that loads again moves no unchanged bytes;
        # behind a password the app's policy keeps no copy at all.
        outgoing["Cache-Control"] = "no-cache"
        if rebase and outgoing.get("Content-Type", "").partition(";")[0] in _TEXT_TYPES:
            if outgoing.get("Content-Encoding", "identity") != "identity":
                return response(http.HTTPStatus.BAD_GATEWAY)
            payload = _rebase_assets(payload, endpoint.path)
            # Tagged by what the browser receives, the rebased text.
            outgoing["ETag"] = f'"{hashlib.sha256(payload).hexdigest()[:32]}"'
            tags = ",".join(request.headers.get_all("If-None-Match")).split(",")
            if upstream.status == 200 and outgoing["ETag"] in map(str.strip, tags):
                return Response(http.HTTPStatus.NOT_MODIFIED, "", Headers(outgoing), b"")
        return Response(upstream.status, "", Headers(outgoing), payload)

    async def websocket(self, connection: WebSocketServerProtocol) -> None:
        matched = self.match(connection.path)
        self._loop = asyncio.get_running_loop()
        with self._lock:
            # Rechecked under the lock: the pane may have gone since the match.
            if matched is not None and self._endpoints.get(matched[0].path) is matched[0]:
                matched[0].connections.add(connection)
            else:
                matched = None
        if matched is None:
            await connection.close(1008, "Viser pane is unavailable")
            return
        endpoint, path = matched

        async def from_client(upstream: WebSocketClientProtocol) -> None:
            async for message in connection:
                if isinstance(message, bytes):
                    try:
                        decoded = msgspec.msgpack.decode(message)
                    except msgspec.DecodeError:
                        await connection.close(1007, "Invalid Viser message")
                        return
                    if isinstance(decoded, dict) and decoded.get("type") in _SHARE_MESSAGES:
                        await connection.close(1008, "Use Leika's authenticated sharing")
                        return
                await upstream.send(message)

        async def from_server(upstream: WebSocketClientProtocol) -> None:
            async for message in upstream:
                await connection.send(message)

        tasks: list[asyncio.Task[None]] = []
        try:
            async with _LoopbackConnect(
                endpoint.url("ws", path),
                subprotocols=[connection.subprotocol] if connection.subprotocol else None,
                max_size=None,
                max_queue=1,
                open_timeout=5,
                # A frozen backend must not hold up closing, or stopping Leika.
                close_timeout=connection.close_timeout,
                compression=None,
            ) as upstream:
                tasks = [
                    asyncio.create_task(relay(upstream)) for relay in (from_client, from_server)
                ]
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
        except (OSError, TimeoutError, ConnectionClosed, InvalidHandshake):
            await connection.close(1011, "Viser connection closed")
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with self._lock:
                endpoint.connections.discard(connection)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.aclose()
            self._session = None
