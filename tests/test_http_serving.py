from __future__ import annotations

import asyncio
import gzip
import hashlib
import http.client
import io
import json
import os
import re
import struct
import warnings
import zlib
from pathlib import Path

import pytest
from PIL import Image
from websockets import Headers
from websockets.http11 import Request

import leika._transport._http_assets as asset_impl
import leika._transport._websocket as websocket_impl
from leika._messages import (
    PageCatalogMessage,
    ThemeConfigurationMessage,
    WorkspaceConfigurationMessage,
)
from leika._transport._http import _PAGE_MESSAGES as PAGE_MESSAGES
from leika._transport._http_assets import HttpAsset, HttpAssetRegistry
from leika._transport._http_security import HttpRequestPolicy, _parse_origin

from .serving import http_get, serving, websock_server


def test_index_is_served_from_memory_with_etags_gzip_304_and_rebuilds(tmp_path: Path) -> None:
    index = tmp_path / "index.html"
    payload = b"<html>Leika</html>" * 200
    index.write_bytes(payload)
    identity = '"' + hashlib.sha256(payload).hexdigest()[:32] + '"'
    gzipped = identity[:-1] + '-gzip"'
    with serving(index_html=index) as server:
        for path in ("/", "/index.html", "/?reload=1"):
            status, headers, body = http_get(server._port, path)
            assert (status, body, headers["etag"]) == (200, payload, identity)
            assert headers["cache-control"] == "no-cache"
            assert headers["vary"] == "Accept-Encoding"
            assert headers["content-type"] == "text/html; charset=utf-8"
            assert "content-encoding" not in headers
        status, headers, body = http_get(server._port, "/", {"Accept-Encoding": "br, GZip"})
        assert (status, headers["content-encoding"], headers["etag"]) == (200, "gzip", gzipped)
        assert gzip.decompress(body) == payload
        for encoding, etag in (("identity", identity), ("gzip", gzipped)):
            for condition in (etag, f"W/{etag}", f'"other", {etag}', "*"):
                conditional = {"Accept-Encoding": encoding, "If-None-Match": condition}
                status, headers, body = http_get(server._port, "/", conditional)
                assert (status, body, headers["etag"]) == (304, b"", etag)
        # Each representation has its own validator.
        assert http_get(server._port, "/", {"If-None-Match": gzipped})[0] == 200

        # A rebuilt client is served without a restart, a same-size one
        # noticed through its modification time.
        index.write_bytes(b"second bundle")
        status, second_headers, second = http_get(server._port, "/", {"If-None-Match": identity})
        assert (status, second) == (200, b"second bundle")
        index.write_bytes(b"SECOND BUNDLE")
        metadata = index.stat()
        os.utime(index, ns=(metadata.st_atime_ns, metadata.st_mtime_ns + 1_000_000_000))
        _, third_headers, third = http_get(server._port, "/")
        assert third == b"SECOND BUNDLE"
        assert len({identity, second_headers["etag"], third_headers["etag"]}) == 3


def test_the_page_carries_the_latest_page_messages_and_its_etag_covers_them(
    tmp_path: Path,
) -> None:
    index = tmp_path / "index.html"
    index.write_bytes(b"<body>%s</body>" % PAGE_MESSAGES % b"")
    page_message_types = (WorkspaceConfigurationMessage, ThemeConfigurationMessage)

    def served(port: int, etag: str = "") -> tuple[int, str, list]:
        status, headers, body = http_get(port, "/", {"If-None-Match": etag})
        script = re.fullmatch(b"<body>%s</body>" % PAGE_MESSAGES % b"(.*)", body, re.DOTALL)
        return status, headers["etag"], json.loads(script.group(1) or "[]") if script else []

    with serving(index_html=index, page_message_types=page_message_types) as server:
        assert served(server._port)[0::2] == (200, [])
        server.queue_message(WorkspaceConfigurationMessage("lab</script>"))
        server.queue_messages_or_raise([ThemeConfigurationMessage("floating", None)])
        server.queue_message(PageCatalogMessage(("default",)))
        _, etag, messages = served(server._port)
        assert messages == [
            {"type": "WorkspaceConfigurationMessage", "workspace_id": "lab</script>"},
            {"type": "ThemeConfigurationMessage", "control_layout": "floating", "theme": None},
        ]
        # Escaped, so a workspace cannot end the script element.
        assert b"lab</script>" not in http_get(server._port, "/")[2]
        assert served(server._port, etag)[0] == 304

        # The latest message of a type takes the place of the last.
        server.queue_message(ThemeConfigurationMessage("right", "dark"))
        status, changed, messages = served(server._port, etag)
        assert (status, messages[0]["type"], messages[1]) == (
            200,
            "WorkspaceConfigurationMessage",
            {"type": "ThemeConfigurationMessage", "control_layout": "right", "theme": "dark"},
        )
        assert changed != etag
    with serving(index_html=index) as server:
        server.queue_message(WorkspaceConfigurationMessage("lab"))
        assert served(server._port)[0::2] == (200, [])


def test_only_the_index_routes_serve_the_client_page(tmp_path: Path) -> None:
    index = tmp_path / "index.html"
    index.write_bytes(b"page")
    (tmp_path / "sibling.js").write_bytes(b"never served")
    with serving(index_html=index) as server:
        for path in ("/sibling.js", "/index.htm", "/index.html/", "/..%2fsibling.js"):
            assert http_get(server._port, path)[0] == 404
        assert http_get(server._port, "/leika-assets/missing")[0] == 404
        index.unlink()
        assert http_get(server._port, "/")[0] == 404
    with serving() as server:
        assert http_get(server._port, "/")[0] == 404


def test_the_pages_own_files_are_served_beside_it_cached_for_good_and_text_compressed(
    tmp_path: Path,
) -> None:
    index = tmp_path / "index.html"
    index.write_bytes(b"page")
    (tmp_path / "assets").mkdir()
    files = {
        "/assets/index-Ab_1-2.js": (b"self.onmessage = () => {};\n" * 200, "text/javascript"),
        "/assets/index-Ab_1-2.css": (b"body { margin: 0 }\n" * 200, "text/css"),
        "/assets/font-Ab_1-2.woff2": (b"wOF2" + bytes(range(256)) * 8, "font/woff2"),
    }
    for path, (payload, _) in files.items():
        (tmp_path / path[1:]).write_bytes(payload)
    brotli = b"the build's Brotli copy"
    (tmp_path / "assets/index-Ab_1-2.js.br").write_bytes(brotli)
    (tmp_path / "assets/notes.txt").write_bytes(b"never served")
    (tmp_path / "secret.js").write_bytes(b"never served")
    with serving(index_html=index) as server:
        for path, (payload, media_type) in files.items():
            text = media_type.startswith("text/")
            for encoding in ("identity", "gzip"):
                status, headers, body = http_get(server._port, path, {"Accept-Encoding": encoding})
                gzipped = headers.get("content-encoding") == "gzip"
                # A font is compressed already.
                assert (status, gzipped) == (200, text and encoding == "gzip")
                assert (gzip.decompress(body) if gzipped else body) == payload
                charset = "; charset=utf-8" if text else ""
                assert headers["content-type"] == media_type + charset
                assert headers["cache-control"] == "public, max-age=31536000, immutable"
                assert headers["vary"] == "Accept-Encoding"
        # A browser that accepts Brotli gets the build's copy where there is one.
        accepts = {"Accept-Encoding": "gzip, deflate, br;q=1.0, zstd"}
        status, headers, body = http_get(server._port, "/assets/index-Ab_1-2.js", accepts)
        assert (status, headers["content-encoding"], body) == (200, "br", brotli)
        assert headers["etag"].endswith('-br"')
        _, headers, body = http_get(server._port, "/assets/index-Ab_1-2.css", accepts)
        assert headers["content-encoding"] == "gzip"
        assert gzip.decompress(body) == files["/assets/index-Ab_1-2.css"][0]
        for path in (
            "/assets/index-Ab_1-2.js.br",
            "/assets/notes.txt",
            "/assets/missing.js",
            "/assets/../secret.js",
            "/assets/..%2fsecret.js",
            "/assets/index-Ab_1-2.js/",
            "/index-Ab_1-2.js",
            "/secret.js",
        ):
            assert http_get(server._port, path)[0] == 404


def test_assets_are_sandboxed_immutable_snapshots_released_on_stop(tmp_path: Path) -> None:
    source = tmp_path / "active.html"
    source.write_text("<script>parent.document.body.textContent = 'owned'</script>")
    with serving(allow_embedding=True) as server:
        first = server.register_http_asset(source).url
        source.write_bytes(b"other")
        second = server.register_http_asset(source).url
        source.unlink()
        status, headers, body = http_get(server._port, first)
        assert (status, body[:8]) == (200, b"<script>")
        assert headers["content-type"] == "text/html"
        assert headers["content-security-policy"] == "sandbox; frame-ancestors 'none'"
        assert headers["cache-control"] == "private, max-age=31536000, immutable"
        assert headers["x-content-type-options"] == "nosniff"
        assert http_get(server._port, second)[2] == b"other"
    registry = server._http_asset_registry
    assert (registry._snapshots, registry._pinned, registry._bytes) == ({}, {}, 0)
    source.write_bytes(b"late")
    with pytest.raises(RuntimeError, match="after server shutdown"):
        server.register_http_asset(source)


def test_assets_are_named_by_content_hash_and_safe_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = HttpAssetRegistry()
    for format in ("PNG", "JPEG", "GIF", "WEBP"):
        picture = tmp_path / f"Figure.{format}"
        Image.new("RGB", (64, 36)).save(picture, format=format)
        digest = hashlib.sha256(picture.read_bytes()).hexdigest()
        url = f"/leika-assets/{digest}.{format.lower()}"
        assert registry.register(picture) == HttpAsset(url, (64, 36))
    # Neither an SVG nor a truncated picture declares a size to trust.
    odd = tmp_path / "notes.bad_suffix"
    for content in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", picture.read_bytes()[:20]):
        odd.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        assert registry.register(odd) == HttpAsset(f"/leika-assets/{digest}", None)
    monkeypatch.setattr(asset_impl, "_HTTP_ASSET_MAX_BYTES", 4)
    odd.write_bytes(b"12345")
    with pytest.raises(ValueError, match="larger"):
        registry.register(odd)


def _png_header(width: int, height: int, crc: int | None = None) -> bytes:
    """A PNG signature and IHDR chunk, with its own CRC or the one given."""
    ihdr = b"IHDR" + struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    crc = zlib.crc32(ihdr) if crc is None else crc
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + ihdr + struct.pack(">I", crc)


def _encoded(format: str, **options: object) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (23, 45)).save(buffer, format=format, **options)
    return buffer.getvalue()


JPEG, GIF = _encoded("JPEG"), _encoded("GIF")


@pytest.mark.parametrize(
    ("content", "size"),
    [
        (_encoded("WEBP", lossless=True), (23, 45)),
        # The frame header behind 40 KB of metadata, as EXIF often puts it.
        (JPEG[:2] + b"\xff\xe1" + struct.pack(">H", 40_002) + bytes(40_000) + JPEG[2:], (23, 45)),
        # A header is all a size needs, whatever follows it.
        (JPEG[: JPEG.index(b"\xff\xc0") + 20], (23, 45)),
        (_png_header(64, 32, crc=0), (64, 32)),
        (b"GIF89a" + struct.pack("<HH", 12, 34), (12, 34)),
        # Declared, not decoded: past Pillow's decompression-bomb limits.
        (_png_header(10_000, 10_000), (10_000, 10_000)),
        (_png_header(100_000, 100_000), (100_000, 100_000)),
        (GIF[:6] + struct.pack("<HH", 0, 10) + GIF[10:], None),
        (b"", None),
        (_png_header(4, 4)[:20], None),
        (b"\xff\xd8\xff\xd9", None),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", None),
    ],
    ids=[
        "lossless-webp",
        "jpeg-behind-metadata",
        "jpeg-truncated-after-frame",
        "png-bad-crc",
        "bare-gif-header",
        "100-mpx",
        "10-gpx",
        "zero-width",
        "empty",
        "truncated-png",
        "jpeg-without-frame",
        "webp-without-payload",
    ],
)
def test_picture_sizes_are_read_from_the_header_alone(
    tmp_path: Path, content: bytes, size: tuple[int, int] | None
) -> None:
    picture = tmp_path / "picture.bin"
    picture.write_bytes(content)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert HttpAssetRegistry().register(picture).pixel_size == size


def test_equal_assets_share_a_snapshot_and_the_oldest_are_evicted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asset_impl, "_HTTP_ASSET_CACHE_MAX_BYTES", 10)
    registry = HttpAssetRegistry()

    def register(name: str, content: bytes) -> str:
        (tmp_path / name).write_bytes(content)
        return registry.register(tmp_path / name).url.removeprefix("/leika-assets/")

    shared = register("first.txt", b"shared")
    older = register("next.txt", b"next")
    # Re-registering equal bytes reuses the snapshot and refreshes its age.
    assert register("copy.txt", b"shared") == shared
    assert registry._bytes == 10
    newest = register("more.txt", b"more")
    assert registry.get(older) is None
    assert [registry.get(name) for name in (shared, newest)] == [
        (b"shared", None, False),
        (b"more", None, False),
    ]
    assert registry._bytes == 10


def test_a_pinned_asset_outlives_evictions_and_is_served_gzipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asset_impl, "_HTTP_ASSET_CACHE_MAX_BYTES", 10)
    script = tmp_path / "runtime.js"
    payload = b"window.Plotly = {};\n" * 100
    script.write_bytes(payload)
    (tmp_path / "large.bin").write_bytes(bytes(11))
    with serving() as server:
        url = server.register_http_asset(script, pinned=True).url
        server.register_http_asset(tmp_path / "large.bin")
        name = url.removeprefix("/leika-assets/")
        status, headers, body = http_get(server._port, url, {"Accept-Encoding": "gzip"})
        assert (status, headers["content-encoding"], headers["etag"]) == (
            200,
            "gzip",
            f'"{name}-gzip"',
        )
        assert (gzip.decompress(body), headers["vary"]) == (payload, "Accept-Encoding")
        assert headers["content-type"] == "text/javascript"
        assert headers["cache-control"] == "public, max-age=31536000, immutable"
        status, headers, body = http_get(server._port, url, {"Accept-Encoding": "identity"})
        assert (status, body, headers["etag"]) == (200, payload, f'"{name}"')
        assert "content-encoding" not in headers
        # A range is of the file's own bytes.
        ranged = {"Accept-Encoding": "gzip", "Range": "bytes=0-5"}
        status, headers, body = http_get(server._port, url, ranged)
        assert (status, body, "content-encoding" in headers) == (206, payload[:6], False)
    assert server._http_asset_registry._pinned == {}


def test_runtime_asset_byte_ranges(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"0123456789")
    cases = [
        ("bytes=2-5", 206, b"2345", "bytes 2-5/10"),
        ("bytes=7-", 206, b"789", "bytes 7-9/10"),
        ("bytes=-3", 206, b"789", "bytes 7-9/10"),
        ("bytes=8-99", 206, b"89", "bytes 8-9/10"),
        ("bytes=10-", 416, b"", "bytes */10"),
        ("bytes=-0", 416, b"", "bytes */10"),
        ("bytes=4-2", 200, b"0123456789", None),
        ("bytes=0-1,3-4", 200, b"0123456789", None),
        ("bytes=nope", 200, b"0123456789", None),
    ]
    with serving() as server:
        url = server.register_http_asset(clip).url
        for value, status, body, content_range in cases:
            actual, headers, payload = http_get(server._port, url, {"Range": value})
            assert (actual, payload, headers.get("content-range")) == (status, body, content_range)
            assert headers["accept-ranges"] == "bytes"
            assert int(headers["content-length"]) == len(body)
        for if_range, status in (('"stale"', 200), (headers["etag"], 206)):
            conditional = {"Range": "bytes=0-1", "If-Range": if_range}
            assert http_get(server._port, url, conditional)[0] == status


def test_http_setup_failure_releases_worker_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    loops: list[asyncio.AbstractEventLoop] = []
    new_event_loop = asyncio.new_event_loop

    def capture_loop() -> asyncio.AbstractEventLoop:
        loops.append(new_event_loop())
        return loops[-1]

    def fail_setup(**_: object) -> None:
        raise OSError("HTTP setup failed")

    monkeypatch.setattr(asyncio, "new_event_loop", capture_loop)
    monkeypatch.setattr(websocket_impl, "HttpRequestHandler", fail_setup)
    server = websock_server()
    with pytest.raises(OSError, match="HTTP setup failed"):
        server.start()
    assert len(loops) == 1 and loops[0].is_closed()
    assert server._background_event_loop is None
    assert server._server_thread is not None and not server._server_thread.is_alive()


REJECTED_ORIGINS = [
    *("https://example.com" + tail for tail in ("/", "?x", "#x", "?", ":99999")),
    *("http://" + host for host in ("user@example.com", "@example.com", "a b", "", "*")),
    *("http://" + host for host in ("under_score.example", "fe80::1", "[::1")),
    "null",
    "ftp://example.com",
]


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        ("http://example.com", ("http", "example.com", 80)),
        ("HTTPS://Example.COM.:443", ("https", "example.com", 443)),
        ("http://[::1]:8080", ("http", "::1", 8080)),
        ("http://[fe80::1%25eth0]:8080", ("http", "fe80::1%eth0", 8080)),
        *[(origin, None) for origin in REJECTED_ORIGINS],
    ],
)
def test_origin_parsing_is_strict(origin: str, expected: tuple[str, str, int] | None) -> None:
    assert _parse_origin(origin) == expected


TUNNEL = "quick.trycloudflare.com"
VIA_TUNNEL = [("Host", TUNNEL), ("X-Forwarded-Proto", "https")]
SECURE = ("https", TUNNEL, 443)


@pytest.mark.parametrize(
    ("bind", "allowed", "headers", "expected"),
    [
        # A wildcard bind takes localhost and IP literals, never an unlisted
        # name: that is DNS rebinding.
        ("0:0:0:0:0:0:0:0", (), [("Host", "attacker.example")], None),
        ("0:0:0:0:0:0:0:0", (), [("Host", "localhost:8080")], ("http", "localhost", 8080)),
        ("0:0:0:0:0:0:0:0", (), [("Host", "192.168.1.5:80")], ("http", "192.168.1.5", 80)),
        ("0:0:0:0:0:0:0:0", (), [("Host", "[::1]:8080")], ("http", "::1", 8080)),
        ("::", ("tail.example",), [("Host", "tail.example:8080")], ("http", "tail.example", 8080)),
        # An explicit bind takes its own name; a loopback bind, any loopback.
        ("dash.example", (), [("Host", "dash.example:9000")], ("http", "dash.example", 9000)),
        ("dash.example", (), [("Host", "other.example:9000")], None),
        ("127.0.0.1", (), [("Host", "localhost:9000")], ("http", "localhost", 9000)),
        ("127.0.0.1", (), [("Host", "[::1]:9000")], ("http", "::1", 9000)),
        ("127.0.0.1", (), [("Host", "a:1"), ("Host", "a:1")], None),
        # A browser Origin must match the effective origin, exactly once.
        (
            "0.0.0.0",
            (),
            [("Host", "1.2.3.4"), ("Origin", "http://1.2.3.4")],
            ("http", "1.2.3.4", 80),
        ),
        ("0.0.0.0", (), [("Host", "1.2.3.4"), ("Origin", "https://evil.example")], None),
        ("0.0.0.0", (), [("Host", "1.2.3.4")] + [("Origin", "http://1.2.3.4")] * 2, None),
        # Only the trusted tunnel may forward, only https, naming only itself.
        ("127.0.0.1", (), [*VIA_TUNNEL, ("Origin", f"https://{TUNNEL}")], SECURE),
        ("127.0.0.1", (), [*VIA_TUNNEL, ("X-Forwarded-Host", TUNNEL)], SECURE),
        ("127.0.0.1", (), [("Host", TUNNEL), ("X-Forwarded-Proto", "http")], None),
        ("127.0.0.1", (), [("Host", TUNNEL), ("X-Forwarded-Proto", "https,http")], None),
        ("127.0.0.1", (), [("Host", TUNNEL), ("X-Forwarded-Host", TUNNEL)], None),
        ("127.0.0.1", (), [*VIA_TUNNEL, ("X-Forwarded-Host", "evil.example")], None),
        ("127.0.0.1", (), [*VIA_TUNNEL, ("X-Forwarded-Host", f"{TUNNEL}:8443")], None),
        ("127.0.0.1", (), [("Host", "untrusted.example"), ("X-Forwarded-Proto", "https")], None),
    ],
)
def test_request_host_origin_and_forwarding_policy(
    bind: str,
    allowed: tuple[str, ...],
    headers: list[tuple[str, str]],
    expected: tuple[str, str, int] | None,
) -> None:
    policy = HttpRequestPolicy(bind, frozenset(allowed), allow_embedding=False)
    policy.trust_proxy_host(TUNNEL)
    assert policy.origin(Request("/", Headers(headers))) == expected


def test_security_headers_and_connection_close_cover_every_response(tmp_path: Path) -> None:
    index = tmp_path / "index.html"
    index.write_bytes(b"ok")
    for allow_embedding in (False, True):
        with serving(index_html=index, allow_embedding=allow_embedding) as server:
            for path in ("/", "/missing"):
                _, headers, _ = http_get(server._port, path)
                assert headers["x-content-type-options"] == "nosniff"
                assert headers["referrer-policy"] == "no-referrer"
                assert headers["cross-origin-resource-policy"] == "same-origin"
                csp = headers.get("content-security-policy")
                assert csp == (None if allow_embedding else "frame-ancestors 'none'")
    with serving(index_html=index) as server:
        # Every response closes, so a keep-alive client reconnects for the next.
        connection = http.client.HTTPConnection("127.0.0.1", server._port, timeout=5)
        for _ in range(2):
            connection.request("GET", "/", headers={"Connection": "keep-alive"})
            response = connection.getresponse()
            assert (response.status, response.getheader("Connection")) == (200, "close")
            assert response.read() == b"ok"
        connection.close()
        # websockets' own handshake errors get the same headers.
        handshake = {
            "Connection": "Upgrade",
            "Upgrade": "websocket",
            "Sec-WebSocket-Version": "13",
            "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
        }
        for method, invalid in (
            ("POST", {}),
            ("GET", {"Sec-WebSocket-Key": "invalid"}),
            ("GET", {"Sec-WebSocket-Protocol": "not a token"}),
        ):
            connection = http.client.HTTPConnection("127.0.0.1", server._port, timeout=5)
            connection.request(method, "/", headers={**handshake, **invalid})
            response = connection.getresponse()
            assert response.status == 400
            assert response.headers.get_all("Connection") == ["close"]
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert response.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
            assert response.read()
            connection.close()
        assert http_get(server._port, "/")[2] == b"ok"
