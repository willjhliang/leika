"""HTTP routing for the client page and its files, runtime assets and embedded Viser panes."""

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
_CLIENT_ASSET = re.compile(r"/assets/[\w-]+\.(?:js|css|woff2)")
"""A file of the client build that its page loads, named by its content hash: its
scripts, its stylesheet and the fonts the stylesheet names."""
_CLIENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",
}
"""Each client file's media type; the text types are worth compressing, while WOFF2
is compressed already."""
_ENFORCED_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css"}
"""Asset types the browser enforces under ``nosniff``, fixed rather than read from
the host's table, which can name another type (Windows reads its registry)."""
_PUBLIC_CODE = "public, max-age=31536000, immutable"
"""Code the same for every app, named by its content hash: the client's files
and pinned runtime assets, which any cache may keep for good."""
_IMMUTABLE = "private, max-age=31536000, immutable"
"""A response named by its content hash, which only the browser may keep."""
_PAGE_MESSAGES = b'<script id="leika-page-messages" type="application/json">%s</script>'
"""The client page's element for the messages it applies before its first render,
empty in the built page."""


def _accepted_encodings(request: Request) -> set[str]:
    """The content codings a request accepts, by name; weights are ignored."""
    values = ",".join(request.headers.get_all("Accept-Encoding")).lower().split(",")
    return {value.partition(";")[0].strip() for value in values}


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
        # Each served client file's identity, content hash and bodies by content
        # coding, rebuilt whenever the file or the page messages change, so a rebuilt
        # client is served without restarting Python and a page's ETag covers the
        # messages it carries.
        self._client_files: dict[Path, tuple[tuple[int, int, bytes], str, dict[str, bytes]]] = {}

    def prepare_headers(self, status: http.HTTPStatus, headers: Headers) -> None:
        if self._auth_guard is not None:
            # Behind a password, the browser alone keeps public code, and no
            # cache keeps the rest, which carries the app's data. No shared
            # cache keeps any response, so none hands an authenticated one to
            # a later anonymous client.
            public = headers.get_all("Cache-Control") == [_PUBLIC_CODE]
            for name in ("Cache-Control", "CDN-Cache-Control"):
                if name in headers:
                    del headers[name]
            headers["Cache-Control"] = _IMMUTABLE if public else "no-store"
            headers["CDN-Cache-Control"] = "no-store"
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
            if _CLIENT_ASSET.fullmatch(url_path):
                return self._client_file_response(request, self._index_html.parent / url_path[1:])
        return response(http.HTTPStatus.NOT_FOUND)

    def _asset_response(self, request: Request, url_path: str) -> Response:
        """Serve an immutable asset, gzipped where the registry keeps a gzip copy
        and the browser accepts it, and single byte ranges for media."""
        name = url_path.removeprefix(_HTTP_ASSET_URL_PREFIX)
        snapshot = self._assets.get(name)
        if snapshot is None:
            return response(http.HTTPStatus.NOT_FOUND)
        payload = snapshot.content
        size = len(payload)
        etag = f'"{name}"'
        headers = {
            "Content-Type": _ENFORCED_TYPES.get(Path(name).suffix)
            or mimetypes.guess_type(name)[0]
            or "application/octet-stream",
            "Cache-Control": _PUBLIC_CODE if snapshot.pinned else _IMMUTABLE,
            "Content-Security-Policy": "sandbox; frame-ancestors 'none'",
            "Accept-Ranges": "bytes",
            "ETag": etag,
        }
        ranges = request.headers.get_all("Range")
        if snapshot.gzipped is not None:
            headers["Vary"] = "Accept-Encoding"
            if not ranges and "gzip" in _accepted_encodings(request):
                headers["ETag"] = f'"{name}-gzip"'
                headers["Content-Encoding"] = "gzip"
                headers["Content-Length"] = str(len(snapshot.gzipped))
                return response(http.HTTPStatus.OK, snapshot.gzipped, headers)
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
        """Serve the page, revalidated by ETag, or one of its content-hashed files,
        cached for good. Text goes to a browser that accepts it as the build's Brotli
        copy beside the file, if any, else gzipped when first asked."""
        content_type = _CLIENT_TYPES[path.suffix]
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
                bodies = {"": content}
                brotli = path.with_name(f"{path.name}.br")
                if brotli.is_file():
                    bodies["br"] = brotli.read_bytes()
                digest = hashlib.sha256(content).hexdigest()[:32]
                cached = self._client_files[path] = identity, digest, bodies
        except OSError:
            return response(http.HTTPStatus.NOT_FOUND)
        _, digest, bodies = cached
        accepted = _accepted_encodings(request) if content_type.startswith("text/") else set()
        if "br" in accepted and "br" in bodies:
            coding = "br"
        else:
            coding = "gzip" if "gzip" in accepted else ""
        etag = f'"{digest}-{coding}"' if coding else f'"{digest}"'
        cache_control = "no-cache" if page else _PUBLIC_CODE
        headers = {"Cache-Control": cache_control, "ETag": etag, "Vary": "Accept-Encoding"}
        candidates = {
            candidate.strip().removeprefix("W/")
            for value in request.headers.get_all("If-None-Match")
            for candidate in value.split(",")
        }
        if candidates & {"*", etag}:
            return response(http.HTTPStatus.NOT_MODIFIED, b"", headers)
        if coding not in bodies:
            bodies[coding] = gzip.compress(bodies[""], mtime=0)
        headers["Content-Type"] = content_type
        headers["Content-Length"] = str(len(bodies[coding]))
        if coding:
            headers["Content-Encoding"] = coding
        return response(http.HTTPStatus.OK, bodies[coding], headers)
