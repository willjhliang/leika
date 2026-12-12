"""HTTP routing for the client page, runtime assets and embedded Viser panes."""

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
        # The client page and its gzip copy with their ETags, rebuilt whenever the
        # file or the page messages change, so a rebuilt client is served without
        # restarting Python and a page's ETag covers the messages it carries.
        self._index_identity: tuple[int, int, bytes] | None = None
        self._index_versions: dict[bool, tuple[bytes, str]] = {}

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
        if url_path in ("/", "/index.html") and self._index_html is not None:
            return self._index_response(request, self._index_html)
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
            "Cache-Control": "private, max-age=31536000, immutable",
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

    def _index_response(self, request: Request, path: Path) -> Response:
        use_gzip = "gzip" in ",".join(request.headers.get_all("Accept-Encoding")).lower()
        messages = self._page_messages()
        try:
            metadata = path.stat()
            identity = (metadata.st_mtime_ns, metadata.st_size, messages)
            if identity != self._index_identity:
                page = path.read_bytes().replace(_PAGE_MESSAGES % b"", _PAGE_MESSAGES % messages, 1)
                etag = hashlib.sha256(page).hexdigest()[:32]
                self._index_versions = {
                    False: (page, f'"{etag}"'),
                    True: (gzip.compress(page, mtime=0), f'"{etag}-gzip"'),
                }
                self._index_identity = identity
        except OSError:
            return response(http.HTTPStatus.NOT_FOUND)
        body, etag = self._index_versions[use_gzip]
        headers = {"Cache-Control": "no-cache", "ETag": etag, "Vary": "Accept-Encoding"}
        candidates = {
            candidate.strip().removeprefix("W/")
            for value in request.headers.get_all("If-None-Match")
            for candidate in value.split(",")
        }
        if candidates & {"*", etag}:
            return response(http.HTTPStatus.NOT_MODIFIED, b"", headers)
        headers["Content-Type"] = "text/html; charset=utf-8"
        headers["Content-Length"] = str(len(body))
        if use_gzip:
            headers["Content-Encoding"] = "gzip"
        return response(http.HTTPStatus.OK, body, headers)
