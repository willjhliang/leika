"""HTTP routing for the client page and its scripts, runtime assets and embedded Viser panes."""

from __future__ import annotations

import gzip
import hashlib
import http
import mimetypes
import re
from collections.abc import Callable
from pathlib import Path

from websockets import Headers
from websockets.http11 import Request, Response

from ._auth import HttpPasswordGuard
from ._http_assets import _HTTP_ASSET_URL_PREFIX, HttpAssetRegistry
from ._http_security import HttpRequestPolicy, is_websocket_upgrade, response
from ._viser_proxy import VISER_PROXY_PREFIX, ViserProxy

_BYTE_RANGE = re.compile(r"bytes=([0-9]*)-([0-9]*)")
_CLIENT_SCRIPT = re.compile(r"/assets/[\w-]+\.js")
"""A script of the client build that its page loads on demand, named by its content
hash, such as the Markdown preview's worker."""
_IMMUTABLE = "private, max-age=31536000, immutable"
_PAGE_MESSAGES = b'<script id="leika-page-messages" type="application/json">%s</script>'
"""The client page's element for the messages it applies before its first render,
empty in the built page."""


def _byte_range(value: str, size: int) -> tuple[int, int] | None:
    """The half-open range one ``Range`` value selects, empty if it is unsatisfiable,
    or None to ignore it: multiple, reversed and malformed ranges are ignored."""
    match = _BYTE_RANGE.fullmatch(value) if len(value) <= 128 else None
    if match is None or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        length = int(last)
        return (max(0, size - length) if length else size), size
    if last and int(last) < int(first):
        return None
    return min(int(first), size), min(int(last) + 1 if last else size, size)


class HttpRequestHandler:
    """HTTP handshake hooks; one instance belongs to one server worker."""

    def __init__(
        self,
        *,
        index_html: Path | None,
        page_messages: Callable[[], bytes],
        assets: HttpAssetRegistry,
        policy: HttpRequestPolicy,
        auth_guard: HttpPasswordGuard | None,
        viser_proxy: ViserProxy,
    ) -> None:
        self._index_html = index_html
        self._page_messages = page_messages
        self._assets = assets
        self._policy = policy
        self._auth_guard = auth_guard
        self._viser_proxy = viser_proxy
        # Each served client file and its gzip copy with their ETags, rebuilt whenever
        # the file or the page messages change, so a rebuilt client is served without
        # restarting Python and a page's ETag covers the messages it carries.
        self._client_files: dict[
            Path, tuple[tuple[int, int, bytes], dict[bool, tuple[bytes, str]]]
        ] = {}

    def prepare_headers(self, status: http.HTTPStatus, headers: Headers) -> None:
        if self._auth_guard is not None:
            # A shared cache must never hand an authenticated response to a
            # later anonymous client.
            for name in ("Cache-Control", "CDN-Cache-Control"):
                if name in headers:
                    del headers[name]
                headers[name] = "no-store"
        self._policy.secure_headers(status, headers)

    async def response_for(self, request: Request) -> Response | None:
        """The response to one request, or None to accept its websocket upgrade."""
        origin = self._policy.origin(request)
        if origin is None:
            return response(http.HTTPStatus.FORBIDDEN, b"FORBIDDEN")
        # Credentials are evaluated only for an accepted browser endpoint.
        if self._auth_guard is not None:
            refusal = self._auth_guard.process(request, secure=origin[0] == "https")
            if refusal is not None:
                return refusal

        upgrade = is_websocket_upgrade(request)
        url_path = request.path.partition("?")[0]
        if url_path.startswith(VISER_PROXY_PREFIX):
            matched = self._viser_proxy.match(request.path)
            if matched is None:
                return response(http.HTTPStatus.NOT_FOUND)
            return None if upgrade else await self._viser_proxy.http_response(request, *matched)
        if upgrade:
            return None
        if url_path.startswith(_HTTP_ASSET_URL_PREFIX):
            return self._asset_response(request, url_path)
        if self._index_html is not None:
            if url_path in ("/", "/index.html"):
                return self._client_file_response(request, self._index_html)
            if _CLIENT_SCRIPT.fullmatch(url_path):
                return self._client_file_response(request, self._index_html.parent / url_path[1:])
        return response(http.HTTPStatus.NOT_FOUND)

    def _asset_response(self, request: Request, url_path: str) -> Response:
        """Serve an immutable asset, including single byte ranges for media."""
        payload = self._assets.get(url_path.removeprefix(_HTTP_ASSET_URL_PREFIX))
        if payload is None:
            return response(http.HTTPStatus.NOT_FOUND)
        size = len(payload)
        etag = '"' + url_path.rsplit("/", 1)[-1] + '"'
        headers = {
            "Content-Type": mimetypes.guess_type(url_path)[0] or "application/octet-stream",
            "Cache-Control": _IMMUTABLE,
            "Content-Security-Policy": "sandbox; frame-ancestors 'none'",
            "Accept-Ranges": "bytes",
            "ETag": etag,
        }
        ranges = request.headers.get_all("Range")
        selected = None
        if len(ranges) == 1 and request.headers.get_all("If-Range") in ([], [etag]):
            selected = _byte_range(ranges[0], size)
        if selected is None:
            start, end, status = 0, size, http.HTTPStatus.OK
        elif selected[0] == selected[1]:
            headers.update({"Content-Range": f"bytes */{size}", "Content-Length": "0"})
            return response(http.HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, b"", headers)
        else:
            (start, end), status = selected, http.HTTPStatus.PARTIAL_CONTENT
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
        headers["Content-Length"] = str(end - start)
        return response(status, payload[start:end], headers)

    def _client_file_response(self, request: Request, path: Path) -> Response:
        """Serve the page, revalidated by ETag, or one of its content-hashed scripts,
        cached for good; gzipped for a browser that accepts it."""
        use_gzip = "gzip" in ",".join(request.headers.get_all("Accept-Encoding")).lower()
        page = path == self._index_html
        messages = self._page_messages() if page else b""
        try:
            metadata = path.stat()
            identity = (metadata.st_mtime_ns, metadata.st_size, messages)
            cached = self._client_files.get(path)
            if cached is None or cached[0] != identity:
                content = path.read_bytes()
                if page:
                    content = content.replace(_PAGE_MESSAGES % b"", _PAGE_MESSAGES % messages, 1)
                etag = hashlib.sha256(content).hexdigest()[:32]
                versions = {
                    False: (content, f'"{etag}"'),
                    True: (gzip.compress(content, mtime=0), f'"{etag}-gzip"'),
                }
                cached = self._client_files[path] = identity, versions
        except OSError:
            return response(http.HTTPStatus.NOT_FOUND)
        body, etag = cached[1][use_gzip]
        cache_control = "no-cache" if page else _IMMUTABLE
        headers = {"Cache-Control": cache_control, "ETag": etag, "Vary": "Accept-Encoding"}
        candidates = {
            candidate.strip().removeprefix("W/")
            for value in request.headers.get_all("If-None-Match")
            for candidate in value.split(",")
        }
        if candidates & {"*", etag}:
            return response(http.HTTPStatus.NOT_MODIFIED, b"", headers)
        headers["Content-Type"] = f"text/{'html' if page else 'javascript'}; charset=utf-8"
        headers["Content-Length"] = str(len(body))
        if use_gzip:
            headers["Content-Encoding"] = "gzip"
        return response(http.HTTPStatus.OK, body, headers)
