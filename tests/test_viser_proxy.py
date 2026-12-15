from __future__ import annotations

import asyncio
import contextlib
import gzip
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import msgspec
import pytest
from websockets import Headers
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.http11 import Response
from websockets.sync.client import connect
from websockets.sync.server import serve
from websockets.utils import accept_key

import leika
from leika._transport._viser_proxy import VISER_PROXY_PREFIX, ViserProxy, _rebase_assets

from .serving import http_get

AUTH = {"x-leika-password": "secret"}


@contextlib.contextmanager
def backend(response=None):
    """A stand-in Viser server: echoes websocket messages and names each HTTP path."""
    requests, messages = [], []

    def process_request(connection, request):
        requests.append(request)
        if response is not None or request.headers.get("Upgrade", "").lower() == "websocket":
            return response
        headers = {
            "Content-Type": "text/plain",
            "Set-Cookie": "backend=must-not-escape",
            "Cache-Control": "public, max-age=86400",
        }
        return Response(200, "OK", Headers(headers), ("viser:" + request.path).encode())

    def handler(connection):
        with contextlib.suppress(ConnectionClosed):
            for message in connection:
                messages.append(message)
                connection.send(message)

    with serve(
        handler,
        "127.0.0.1",
        0,
        process_request=process_request,
        select_subprotocol=lambda connection, protocols: next(iter(protocols), None),
    ) as listener:
        threading.Thread(target=listener.serve_forever, daemon=True).start()
        port = listener.socket.getsockname()[1]
        try:
            yield (
                SimpleNamespace(get_host=lambda: "127.0.0.1", get_port=lambda: port),
                requests,
                messages,
            )
        finally:
            listener.shutdown()


@pytest.fixture
def protected():
    with leika.Server(host="127.0.0.1", port=0, password="secret", verbose=False) as server:
        yield server


def get(server, path, headers=None):
    return http_get(server.port, path, headers)


def login(server):
    status, headers, _ = get(server, "/auth/session", AUTH)
    assert status == 204
    return {"Cookie": headers["set-cookie"].split(";", 1)[0]}


def websocket_url(server, path):
    return server.url.replace("http:", "ws:") + path.rstrip("/")


def test_password_protects_proxy_assets_and_both_websocket_routes(protected):
    with backend() as (target, requests, messages):
        pane = protected.panes.add_viser(target)
        assert pane.url.startswith(VISER_PROXY_PREFIX)
        for path in ("/", pane.url, pane.url + "assets/client.js"):
            assert get(protected, path)[0] == 401
        for path in ("/", pane.url):
            with pytest.raises(InvalidStatus) as error:
                connect(websocket_url(protected, path))
            assert error.value.response.status_code == 401
        assert requests == []
        cookie = login(protected)
        status, headers, body = get(protected, pane.url + "assets/client.js?x=1", cookie)
        assert (status, body) == (200, b"viser:/assets/client.js?x=1")
        assert headers["content-security-policy"] == "frame-ancestors 'self'"
        assert headers["cache-control"] == headers["cdn-cache-control"] == "no-store"
        assert "set-cookie" not in headers
        assert get(protected, pane.url + "assets/second.js", cookie)[0] == 200
        url = websocket_url(protected, pane.url)
        with connect(url, additional_headers=cookie, subprotocols=["viser-vtest"]) as ws:
            assert ws.subprotocol == "viser-vtest"
            payload = msgspec.msgpack.encode({"type": "Camera", "position": [1, 2, 3]})
            ws.send(payload)
            assert ws.recv(timeout=5) == payload
        assert messages == [payload]
        for request in requests:
            for name in ("Cookie", "x-leika-password", "Origin"):
                assert name not in request.headers


def test_proxy_enforces_host_origin_and_path_boundaries(protected):
    with backend() as (target, requests, _):
        pane = protected.panes.add_viser(target)
        for extra in (
            {"Host": "attacker.example"},
            {"Origin": "https://attacker.example"},
            {"X-Forwarded-Proto": "https"},
        ):
            assert get(protected, pane.url, AUTH | extra)[0] == 403
        for suffix in ("%2e%2e/.env", "a%5c..%5csecret", "%00"):
            assert get(protected, pane.url + suffix, AUTH)[0] == 404
        assert get(protected, VISER_PROXY_PREFIX + "unregistered/", AUTH)[0] == 404
        with pytest.raises(InvalidStatus) as error:
            url = websocket_url(protected, pane.url)
            connect(url, origin="https://attacker.example", additional_headers=AUTH)
        assert error.value.response.status_code == 403
        assert requests == []


def test_proxy_routes_are_retired_on_update_remove_and_failed_add(protected):
    with backend() as (target, _, _):
        pane = protected.panes.add_viser(target, pane_id="scene")
        route = pane.url
        cookie = login(protected)
        pane.update(target)
        assert pane.url == route
        with pytest.raises(ValueError, match="already exists"):
            protected.panes.add_viser(target, pane_id="scene")
        proxy = protected._websock_server._viser_proxy
        assert len(proxy._endpoints) == 1
        with connect(websocket_url(protected, pane.url), additional_headers=cookie) as ws:
            pane.update("https://external.example/scene")
            with pytest.raises(ConnectionClosed):
                ws.recv(timeout=5)
        assert (get(protected, route, cookie)[0], proxy._endpoints) == (404, {})
        pane.update(target)
        route = pane.url
        pane.remove()
        assert (get(protected, route, cookie)[0], proxy._endpoints) == (404, {})


def test_protected_embedding_requires_loopback_and_keeps_explicit_urls(protected):
    for host in ("0.0.0.0", "::", "192.0.2.1", "external.example"):
        target = SimpleNamespace(get_host=lambda: host, get_port=lambda: 8082)
        with pytest.raises(ValueError, match="loopback"):
            protected.panes.add_viser(target)
    direct = protected.panes.add_viser("https://external.example/scene")
    assert direct.url == "https://external.example/scene"
    assert protected._websock_server._viser_proxy._endpoints == {}


@pytest.mark.parametrize("kind", ["ShareUrlRequest", "ShareUrlDisconnect"])
def test_embedded_client_cannot_open_an_independent_tunnel(protected, kind):
    with backend() as (target, _, messages):
        pane = protected.panes.add_viser(target)
        url = websocket_url(protected, pane.url)
        with connect(url, additional_headers=login(protected)) as ws:
            ws.send(msgspec.msgpack.encode({"type": kind}))
            with pytest.raises(ConnectionClosed) as error:
                ws.recv(timeout=5)
            assert error.value.rcvd.code == 1008
        assert messages == []


def test_legacy_asset_urls_stay_with_their_pane():
    source = b"""<script src="/assets/app.js"></script> new Worker('/assets/worker.js')
        new URL("/assets/sort.wasm", import.meta.url); "/logo.svg"; "/manifest.json";
        "https://example.org/assets/remote.js"; "./assets/relative.js"
        @font-face{src:url(/Inter-VariableFont_slnt,wght.ttf)} url(//cdn.example.org/a.ttf)"""
    first = (VISER_PROXY_PREFIX + "first/").encode()
    rewritten = _rebase_assets(source, first.decode())
    assert rewritten.count(first) == 6
    assert b"url(" + first + b"Inter-VariableFont_slnt,wght.ttf)" in rewritten
    for kept in (b"url(//cdn.example.org/a.ttf)", b'"https://example.org/assets/remote.js"'):
        assert kept in rewritten
    assert b'"./assets/relative.js"' in rewritten
    assert first not in _rebase_assets(source, VISER_PROXY_PREFIX + "second/")


def test_proxy_preserves_encoded_binary_representations_and_ranges(protected):
    payload = gzip.compress(b"binary scene asset")
    headers = {"Content-Encoding": "gzip", "Content-Range": "bytes 0-3/10", "ETag": '"asset"'}
    with backend(Response(206, "Partial Content", Headers(headers), payload)) as (
        target,
        requests,
        _,
    ):
        pane = protected.panes.add_viser(target)
        ranged = login(protected) | {"Range": "bytes=0-3", "Accept-Encoding": "gzip"}
        status, received, body = get(protected, pane.url + "asset.bin", ranged)
        assert (status, body) == (206, payload)
        for name, value in headers.items():
            assert received[name.lower()] == value
        assert requests[0].headers["Range"] == "bytes=0-3"
        assert requests[0].headers["Accept-Encoding"] == "gzip"


def test_proxy_never_follows_http_or_websocket_redirects(protected):
    with backend() as (destination, reached, _):
        location = {"Location": f"http://127.0.0.1:{destination.get_port()}/"}
        with backend(Response(302, "Found", Headers(location))) as (target, _, _):
            pane = protected.panes.add_viser(target)
            cookie = login(protected)
            status, headers, _ = get(protected, pane.url, cookie)
            assert (status, "location" in headers) == (302, False)
            with connect(websocket_url(protected, pane.url), additional_headers=cookie) as ws:
                with pytest.raises(ConnectionClosed) as error:
                    ws.recv(timeout=5)
                assert error.value.rcvd.code == 1011
        assert reached == []


def test_shutdown_closes_proxy_sockets_and_http_pool(protected):
    with backend() as (target, _, _):
        pane = protected.panes.add_viser(target)
        cookie = login(protected)
        assert get(protected, pane.url, cookie)[0] == 200
        proxy = protected._websock_server._viser_proxy
        assert proxy._session is not None
        with connect(websocket_url(protected, pane.url), additional_headers=cookie) as ws:
            ws.send(msgspec.msgpack.encode({"type": "Camera"}))
            ws.recv(timeout=5)
            protected.stop()
            with pytest.raises(ConnectionClosed):
                ws.recv(timeout=5)
        assert proxy._session is None
        assert all(not endpoint.connections for endpoint in proxy._endpoints.values())


def test_a_frozen_backend_does_not_hold_up_stopping():
    """A backend that accepts the scene connection and then never answers,
    as a stopped or hung Viser process does, is cut off like a silent browser."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        accepted = []
        answered = threading.Event()

        def accept_and_go_silent():
            upstream, _ = listener.accept()
            accepted.append(upstream)
            request = upstream.recv(65536).decode()
            key = next(
                line.split(":", 1)[1].strip()
                for line in request.split("\r\n")
                if line.lower().startswith("sec-websocket-key:")
            )
            upstream.sendall(
                b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                b"Connection: Upgrade\r\nSec-WebSocket-Accept: "
                + accept_key(key).encode()
                + b"\r\n\r\n"
            )
            answered.set()

        threading.Thread(target=accept_and_go_silent, daemon=True).start()
        port = listener.getsockname()[1]
        target = SimpleNamespace(get_host=lambda: "127.0.0.1", get_port=lambda: port)
        server = leika.Server(host="127.0.0.1", port=0, verbose=False)
        try:
            pane = server.panes.add_viser(target)
            with connect(websocket_url(server, pane.url)):
                assert answered.wait(5)
                started = time.monotonic()
                server.stop()
                assert time.monotonic() - started < 5
        finally:
            server.stop()
            for upstream in accepted:
                upstream.close()


def test_a_page_request_to_a_frozen_backend_does_not_hold_up_stopping():
    """A scene page or asset requested from a backend that never answers is
    dropped at stop rather than waited for."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        target = SimpleNamespace(get_host=lambda: "127.0.0.1", get_port=lambda: port)
        server = leika.Server(host="127.0.0.1", port=0, verbose=False)
        try:
            pane = server.panes.add_viser(target)
            with socket.create_connection(("127.0.0.1", server.port)) as browser:
                browser.sendall(
                    f"GET {pane.url} HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n\r\n".encode()
                )
                # The request has reached the backend, which never answers.
                upstream, _ = listener.accept()
                with upstream:
                    started = time.monotonic()
                    server.stop()
                    assert time.monotonic() - started < 2
        finally:
            server.stop()


def test_stopping_outlasts_a_request_that_absorbs_a_cancellation(monkeypatch):
    """AnyIO's connect absorbs a cancellation that lands just as it connects,
    so a request to a frozen backend may survive the first one: stopping
    cancels it again rather than waiting it out."""
    fetching = threading.Event()

    async def absorbs_one_cancellation(*_):
        fetching.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            await asyncio.sleep(60)

    monkeypatch.setattr(ViserProxy, "http_response", absorbs_one_cancellation)
    target = SimpleNamespace(get_host=lambda: "127.0.0.1", get_port=lambda: 1)
    server = leika.Server(host="127.0.0.1", port=0, verbose=False)
    try:
        pane = server.panes.add_viser(target)
        with socket.create_connection(("127.0.0.1", server.port)) as browser:
            browser.sendall(
                f"GET {pane.url} HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n\r\n".encode()
            )
            assert fetching.wait(5)
            started = time.monotonic()
            server.stop()
            assert time.monotonic() - started < 2
    finally:
        server.stop()


def test_importing_leika_defers_the_proxy_http_client() -> None:
    """httpcore costs about a second to import; only a Viser pane needs it."""
    code = "import sys, leika; assert 'httpcore' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_an_open_server_revalidates_a_scene_page_instead_of_sending_it_again():
    """A Viser client page is rebased, tagged by its rebased text and
    revalidated, so a scene loaded again moves no unchanged bytes."""
    page = Response(
        200, "OK", Headers({"Content-Type": "text/html"}), b'<script src="/assets/a.js">'
    )
    with leika.Server(host="127.0.0.1", port=0, verbose=False) as server:
        with backend(page) as (target, requests, _):
            pane = server.panes.add_viser(target)
            status, headers, body = get(server, pane.url)
            assert (status, headers["cache-control"]) == (200, "no-cache")
            assert pane.url.encode() in body
            tag = headers["etag"]
            status, headers, body = get(server, pane.url, {"If-None-Match": f'"other", {tag}'})
            assert (status, body, headers["etag"]) == (304, b"", tag)
            assert len(requests) == 2
