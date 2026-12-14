from __future__ import annotations

import contextlib
import re
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from websockets import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Request

import leika._transport._auth as auth_module
from leika._transport._auth import (
    AUTH_PATH,
    PASSWORD_HEADER,
    HttpPasswordGuard,
)
from leika._transport._websocket import WebsockServer

from .serving import http_get, serving, ws_connect

PASSWORD = "open sesame"
# URL-encoded, as the login page's `fetch` sends it: header values must be
# ASCII, and encoding lets any password through.
PASSWORD_ENCODED = "open%20sesame"
INDEX = b"<html>Leika</html>"


@contextlib.contextmanager
def _protected(tmp_path: Path) -> Iterator[WebsockServer]:
    index = tmp_path / "index.html"
    index.write_bytes(INDEX)
    with serving(index_html=index, password=PASSWORD) as server:
        yield server


def _login(port: int, headers: dict[str, str] | None = None) -> str:
    """Log in with the right password, returning the ``Set-Cookie`` value."""
    login = {PASSWORD_HEADER: PASSWORD_ENCODED, **(headers or {})}
    status, response, _ = http_get(port, AUTH_PATH, login)
    assert status == 204
    assert "; Path=/; HttpOnly; SameSite=Lax" in response["set-cookie"]
    return response["set-cookie"]


def _session(port: int) -> dict[str, str]:
    return {"Cookie": _login(port).split(";", 1)[0]}


def test_password_gates_every_path_and_the_websocket(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/worker.js").write_bytes(b"worker")
    with _protected(tmp_path) as server:
        # Anonymous requests get the uncacheable login page on every path.
        for path in ("/", "/index.html", "/assets/worker.js", "/missing"):
            status, headers, body = http_get(server._port, path)
            assert (status, b"password" in body) == (401, True)
            assert headers["cache-control"] == "no-store"
            assert headers["cross-origin-resource-policy"] == "same-origin"
        # A wrong or absent password is turned away without a cookie.
        for login_headers in ({}, {PASSWORD_HEADER: "wrong"}):
            status, headers, _ = http_get(server._port, AUTH_PATH, login_headers)
            assert (status, "set-cookie" in headers) == (403, False)
        # The session cookie, or the password header itself (curl), unlocks the page.
        cookie = _session(server._port)
        assert http_get(server._port, "/", cookie)[::2] == (200, INDEX)
        assert http_get(server._port, "/", {PASSWORD_HEADER: PASSWORD_ENCODED})[::2] == (200, INDEX)
        assert http_get(server._port, "/assets/worker.js", cookie)[::2] == (200, b"worker")

        # The handshake is refused before the protocol check or any accounting.
        url = f"ws://127.0.0.1:{server._port}"
        with pytest.raises(InvalidStatus) as rejected:
            ws_connect(url)
        assert rejected.value.response.status_code == 401
        with ws_connect(url, additional_headers=cookie) as websocket:
            assert websocket.protocol.close_code is None


CLIENT_SOURCES = Path(auth_module.__file__).parents[1] / "client" / "src"
needs_client_sources = pytest.mark.skipif(
    not CLIENT_SOURCES.is_dir(), reason="the sdist carries the built client, not its sources"
)


@needs_client_sources
def test_the_login_page_reads_the_theme_the_client_stores() -> None:
    settings = (CLIENT_SOURCES / "ClientSettings.ts").read_text()
    key = re.search(r'CLIENT_SETTINGS_STORAGE_KEY = "([^"]+)"', settings)
    assert key is not None and "darkMode: [null, true, false]" in settings
    page = auth_module._LOGIN_PAGE.decode()
    assert f'localStorage.getItem("{key[1]}")' in page and "stored.darkMode" in page


def _tokens(css: str, selector: str) -> dict[str, str]:
    """The custom properties in `selector`'s first rule, comments dropped."""
    rule = re.search(rf"^\s*{re.escape(selector)} \{{(.*?)\}}", css, re.MULTILINE | re.DOTALL)
    assert rule is not None, selector
    body = re.sub(r"/\*.*?\*/", "", rule[1], flags=re.DOTALL)
    pairs = (declaration.split(":", 1) for declaration in body.split(";") if declaration.strip())
    return {name.strip(): " ".join(value.split()) for name, value in pairs}


@needs_client_sources
def test_the_login_page_paints_the_apps_tokens() -> None:
    """Every token the login page declares has the app's value, in either
    scheme, so the page cannot drift from the theme it leads into."""
    css = (CLIENT_SOURCES / "index.css").read_text()
    page = auth_module._LOGIN_PAGE.decode()
    app_light = _tokens(css, ":root")
    login_light = _tokens(page, ":root")
    schemes = (
        (app_light, login_light),
        (app_light | _tokens(css, ".dark"), login_light | _tokens(page, ".dark")),
    )
    for app, login in schemes:

        def resolved(value: str, app: dict[str, str] = app) -> str:
            while reference := re.fullmatch(r"var\((--[\w-]+)\)", value):
                value = app[reference[1]]
            return value

        assert {name: resolved(app[name]) for name in login} == login


def test_only_the_trusted_tunnel_gets_a_secure_cookie(tmp_path: Path) -> None:
    with _protected(tmp_path) as server:
        # Forwarding headers are refused until the exact tunnel host is trusted.
        forwarded = {PASSWORD_HEADER: PASSWORD_ENCODED, "X-Forwarded-Proto": "https"}
        assert http_get(server._port, AUTH_PATH, forwarded)[0] == 403
        server.trust_proxy_host("fake.trycloudflare.com")
        tunnel = {"Host": "fake.trycloudflare.com", "X-Forwarded-Proto": "https"}
        assert "; Secure" in _login(server._port, tunnel)
        # Plain localhost HTTP must not mark it Secure, or the browser drops it.
        assert "Secure" not in _login(server._port)


def test_repeated_wrong_passwords_are_throttled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth_module, "FAILURE_WINDOW_SECONDS", 0.3)
    with _protected(tmp_path) as server:
        # A session issued before the lockout rides through it.
        cookie = _session(server._port)
        for _ in range(auth_module.MAX_PASSWORD_FAILURES):
            assert http_get(server._port, "/", {PASSWORD_HEADER: "wrong"})[0] == 401
        # Locked out: even the right password is refused wherever a password is
        # accepted, and the login endpoint says why.
        assert http_get(server._port, "/", {PASSWORD_HEADER: PASSWORD_ENCODED})[0] == 401
        assert http_get(server._port, AUTH_PATH, {PASSWORD_HEADER: PASSWORD_ENCODED})[0] == 429
        # Sessions are untouched, and anonymous requests still get the login page.
        assert http_get(server._port, "/", cookie)[0] == 200
        assert http_get(server._port, "/")[0] == 401
        time.sleep(0.35)
        assert http_get(server._port, "/", {PASSWORD_HEADER: PASSWORD_ENCODED})[0] == 200


@pytest.mark.parametrize(
    ("path", "headers", "status"),
    [
        (AUTH_PATH, [(PASSWORD_HEADER, PASSWORD_ENCODED)] * 2, 403),
        ("/", [("Cookie", 'leika_session="unterminated')], 401),
        ("/", [("Cookie", 'leika_session="é"')], 401),
        ("/", [("Cookie", r'leika_session="\351"')], 401),
    ],
    ids=["duplicate-password", "unterminated-cookie", "non-ascii-cookie", "escaped-cookie"],
)
def test_malformed_credentials_are_cleanly_rejected(
    path: str, headers: list[tuple[str, str]], status: int
) -> None:
    response = HttpPasswordGuard(PASSWORD).process(Request(path, Headers(headers)))
    assert response is not None and response.status_code == status


PUBLIC = "public, max-age=31536000, immutable"
PRIVATE = "private, max-age=31536000, immutable"


@pytest.mark.parametrize("password", [None, PASSWORD], ids=["open", "protected"])
def test_behind_a_password_browsers_keep_only_public_code(
    tmp_path: Path, password: str | None
) -> None:
    """Public code, the client's files and pinned runtimes, is cached for
    good; behind a password by the browser alone, and every response that
    carries the app's data is no-store. No CDN stores a protected response."""
    index = tmp_path / "index.html"
    index.write_bytes(INDEX)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/index-Ab1.js").write_bytes(b"code")
    (tmp_path / "runtime.js").write_bytes(b"window.Plotly = {};")
    (tmp_path / "private.png").write_bytes(b"private asset")
    with serving(index_html=index, password=password) as server:
        session = {} if password is None else _session(server._port)
        runtime = server.register_http_asset(tmp_path / "runtime.js", pinned=True).url
        data = server.register_http_asset(tmp_path / "private.png").url
        # Each response's Cache-Control without a password and behind one.
        cases = [
            ("/", {}, "no-cache", "no-store"),
            ("/assets/index-Ab1.js", {}, PUBLIC, PRIVATE),
            # A revalidated file answers as the file it confirms.
            ("/assets/index-Ab1.js", {"If-None-Match": "*"}, PUBLIC, PRIVATE),
            (runtime, {}, PUBLIC, PRIVATE),
            (data, {}, PRIVATE, "no-store"),
            ("/missing", {}, None, "no-store"),
        ]
        for path, request_headers, open_value, protected_value in cases:
            _, headers, _ = http_get(server._port, path, {**session, **request_headers})
            assert headers.get("cache-control") == (protected_value if password else open_value)
            assert headers.get("cdn-cache-control") == ("no-store" if password else None)
            # Cached or not, each stays behind the password.
            assert password is None or http_get(server._port, path)[0] == 401
        if password is None:
            return
        # The login page, a login and the websocket handshake carry no data
        # worth keeping either.
        login = {PASSWORD_HEADER: PASSWORD_ENCODED}
        responses = [http_get(server._port, "/")[1], http_get(server._port, AUTH_PATH, login)[1]]
        with ws_connect(f"ws://127.0.0.1:{server._port}", additional_headers=session) as websocket:
            # Looked up case-insensitively, so it reads like the dicts above.
            responses.append(websocket.response.headers)
        for headers in responses:
            assert headers["cache-control"] == headers["cdn-cache-control"] == "no-store"
