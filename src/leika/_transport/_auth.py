"""Password gate for every HTTP request and websocket handshake.

The ``websockets`` handshake hook parses only GET requests, so the login page
sends the password in a header via ``fetch`` and receives a session cookie,
which the browser then sends with every request, the websocket included.
"""

from __future__ import annotations

import http
import secrets
import time
from collections import deque
from hmac import compare_digest
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import unquote

from websockets.http11 import Request, Response

from ._http_security import is_websocket_upgrade, response

AUTH_PATH = "/auth/session"
COOKIE_NAME = "leika_session"
PASSWORD_HEADER = "x-leika-password"

# Ten wrong guesses a minute is beyond any human's typos but caps an online
# brute force. Global, not per client: through a tunnel, addresses are cheap.
MAX_PASSWORD_FAILURES = 10
FAILURE_WINDOW_SECONDS = 60.0
MAX_PASSWORD_BYTES = 1024
MAX_PASSWORD_HEADER_CHARS = 4096

# The login page renders in the client's faces, but the client's inlined fonts
# sit behind the gate: these latin subsets are served before auth.
FONT_PATH = "/auth/font.woff2"
WORDMARK_FONT_PATH = "/auth/wordmark.woff2"
_FONTS = {
    url_path: (Path(__file__).resolve().parent / name).read_bytes()
    for url_path, name in (
        (FONT_PATH, "geist-latin-wght-normal.woff2"),
        (WORDMARK_FONT_PATH, "almarai-latin-400.woff2"),
    )
}


class HttpPasswordGuard:
    """Gate every request behind a password or this process's session cookie.

    The password is also accepted, URL-encoded, in the ``x-leika-password``
    header on any path, which is what the login page and ``curl`` use. After
    ``MAX_PASSWORD_FAILURES`` wrong passwords within ``FAILURE_WINDOW_SECONDS``,
    no password is evaluated until the window drains; session cookies keep
    working throughout.
    """

    def __init__(self, password: str) -> None:
        try:
            encoded = password.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("password must contain valid Unicode.") from error
        if not encoded:
            raise ValueError("password must not be empty.")
        if len(encoded) > MAX_PASSWORD_BYTES:
            raise ValueError("password must be at most 1024 UTF-8 bytes.")
        self._password_bytes = encoded
        self._session_token = secrets.token_urlsafe(32)
        self._failure_times: deque[float] = deque(maxlen=MAX_PASSWORD_FAILURES)

    def process(self, request: Request, *, secure: bool = False) -> Response | None:
        """Check one request. ``None`` means authenticated: let it through."""
        path = request.path.partition("?")[0]
        if path in _FONTS:
            # A font discloses nothing about the workspace.
            return response(http.HTTPStatus.OK, _FONTS[path], {"Content-Type": "font/woff2"})
        if path == AUTH_PATH:
            return self._handle_login(request, secure=secure)
        if self._authenticated(request):
            return None
        if is_websocket_upgrade(request):
            # Refused at the handshake, before any connection accounting.
            return _plain(http.HTTPStatus.UNAUTHORIZED)
        return response(
            http.HTTPStatus.UNAUTHORIZED, _LOGIN_PAGE, {"Content-Type": "text/html; charset=utf-8"}
        )

    def _handle_login(self, request: Request, *, secure: bool) -> Response:
        if self._throttled():
            return _plain(http.HTTPStatus.TOO_MANY_REQUESTS)
        if not self._password_matches(request):
            return _plain(http.HTTPStatus.FORBIDDEN)
        cookie = f"{COOKIE_NAME}={self._session_token}; Path=/; HttpOnly; SameSite=Lax"
        # Only over TLS (a tunnel): over plain http://localhost it strands the cookie.
        if secure:
            cookie += "; Secure"
        return response(http.HTTPStatus.NO_CONTENT, b"", {"Set-Cookie": cookie})

    def _authenticated(self, request: Request) -> bool:
        cookie: SimpleCookie = SimpleCookie()
        try:
            # A client may fold cookies into several headers.
            for header_value in request.headers.get_all("Cookie"):
                cookie.load(header_value)
        except CookieError:
            return False
        morsel = cookie.get(COOKIE_NAME)
        if (
            morsel is not None
            and morsel.value.isascii()
            and compare_digest(morsel.value, self._session_token)
        ):
            return True
        return self._password_matches(request)

    def _password_matches(self, request: Request) -> bool:
        headers = request.headers.get_all(PASSWORD_HEADER)
        # No header is anonymous browsing, not a guess; duplicates are malformed.
        if len(headers) != 1 or len(headers[0]) > MAX_PASSWORD_HEADER_CHARS:
            return False
        if self._throttled():
            return False
        # URL-encoded so any password survives fetch's ASCII-only header rule.
        try:
            supplied = unquote(headers[0]).encode("utf-8")
        except UnicodeEncodeError:
            return False
        if len(supplied) <= MAX_PASSWORD_BYTES and compare_digest(supplied, self._password_bytes):
            self._failure_times.clear()
            return True
        self._failure_times.append(time.monotonic())
        return False

    def _throttled(self) -> bool:
        return (
            len(self._failure_times) == MAX_PASSWORD_FAILURES
            and time.monotonic() - self._failure_times[0] < FAILURE_WINDOW_SECONDS
        )


def _plain(status: http.HTTPStatus) -> Response:
    body = status.phrase.upper().encode()
    return response(status, body, {"Content-Type": "text/plain; charset=utf-8"})


# Self-contained, since no client asset is reachable before login, but it
# mirrors the client: the tokens are `index.css`'s light and `.dark` values, the
# card, input and button transcribe the shadcn components' Tailwind recipes,
# and a stored `darkMode` setting outranks the OS preference, as in the app.
_LOGIN_PAGE = (
    """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>leika</title>
    <script>
      // Before the first paint, resolved as the app resolves it.
      (() => {
        let dark = matchMedia("(prefers-color-scheme: dark)").matches;
        try {
          const stored = JSON.parse(localStorage.getItem("leika.settings.v2"));
          if (stored && typeof stored.darkMode === "boolean") dark = stored.darkMode;
        } catch {}
        document.documentElement.classList.toggle("dark", dark);
        document.documentElement.style.colorScheme = dark ? "dark" : "light";
      })();
    </script>
    <style>
      @font-face {
        font-family: "Geist Variable";
        font-style: normal;
        font-display: swap;
        font-weight: 100 900;
        src: url(__FONT_PATH__) format("woff2-variations");
        unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6,
          U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122,
          U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
      }
      @font-face {
        font-family: "Almarai";
        font-style: normal;
        font-display: swap;
        font-weight: 400;
        src: url(__WORDMARK_FONT_PATH__) format("woff2");
      }
      :root {
        --background: oklch(1 0 0);
        --foreground: oklch(0.145 0 0);
        --card: oklch(1 0 0);
        --card-foreground: oklch(0.145 0 0);
        --primary: oklch(0.205 0 0);
        --primary-foreground: oklch(0.985 0 0);
        --muted-foreground: oklch(0.556 0 0);
        --destructive: oklch(0.577 0.245 27.325);
        --input: oklch(0.922 0 0);
        --ring: oklch(0.708 0 0);
        --radius: 0.25rem;
      }
      .dark {
        --background: oklch(0.145 0 0);
        --foreground: oklch(0.985 0 0);
        --card: oklch(0.205 0 0);
        --card-foreground: oklch(0.985 0 0);
        --primary: oklch(0.922 0 0);
        --primary-foreground: oklch(0.205 0 0);
        --muted-foreground: oklch(0.708 0 0);
        --destructive: oklch(0.704 0.191 22.216);
        --input: oklch(1 0 0 / 15%);
        --ring: oklch(0.556 0 0);
      }
      * {
        box-sizing: border-box;
      }
      body {
        margin: 0;
        min-height: 100vh;
        display: flex;
        align-items: center;
        justify-content: center;
        background: var(--background);
        color: var(--foreground);
        font-family: "Geist Variable", sans-serif;
        font-size: 0.8125rem;
        font-weight: 300;
        line-height: 1.4285714;
      }
      /* Card, plus the app's shadow-md: in light mode card and background
         are the same white, and the glow draws the boundary. */
      form {
        width: min(20rem, calc(100vw - 2rem));
        display: flex;
        flex-direction: column;
        gap: 1rem;
        padding: 1rem 0;
        background: var(--card);
        color: var(--card-foreground);
        border-radius: calc(var(--radius) * 1.4);
        box-shadow:
          0 0 0 1px color-mix(in oklab, var(--foreground) 10%, transparent),
          0 0 8px oklch(0 0 0 / 0.16);
      }
      header {
        display: grid;
        gap: 0.25rem;
        padding: 0 1rem;
      }
      /* The brand lockup, as the docs' leika.css composes it. */
      #title {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 0.1875em;
        font-family: "Almarai", "Geist Variable", sans-serif;
        font-size: 1.5rem;
        font-weight: 400;
        letter-spacing: -0.03em;
        margin-bottom: 0.25rem;
      }
      #title svg {
        width: 1.275em;
        height: auto;
      }
      #description {
        margin: 0;
        color: var(--muted-foreground);
      }
      #content {
        display: flex;
        flex-direction: column;
        gap: 0.75rem;
        padding: 0 1rem;
      }
      input {
        height: 2rem;
        width: 100%;
        min-width: 0;
        border-radius: var(--radius);
        border: 1px solid var(--input);
        background: transparent;
        padding: 0.25rem 0.625rem;
        font: inherit;
        color: inherit;
        outline: none;
        transition:
          color 0.15s cubic-bezier(0.4, 0, 0.2, 1),
          background-color 0.15s cubic-bezier(0.4, 0, 0.2, 1),
          border-color 0.15s cubic-bezier(0.4, 0, 0.2, 1);
      }
      input::placeholder {
        color: var(--muted-foreground);
      }
      input:focus-visible {
        border-color: var(--ring);
      }
      .dark input {
        background: color-mix(in oklab, var(--input) 30%, transparent);
      }
      button {
        height: 2rem;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 0.375rem;
        padding: 0 0.625rem;
        border-radius: var(--radius);
        border: 1px solid transparent;
        background: var(--primary) padding-box;
        color: var(--primary-foreground);
        font: inherit;
        font-weight: 400;
        white-space: nowrap;
        user-select: none;
        cursor: default;
        outline: none;
        transition: all 0.15s cubic-bezier(0.4, 0, 0.2, 1);
      }
      button:hover {
        background: color-mix(in oklab, var(--primary) 80%, transparent) padding-box;
      }
      button:active {
        transform: translateY(1px);
      }
      button:focus-visible {
        border-color: var(--ring);
      }
      /* A wrong password shakes the button, decaying like a headshake. */
      @keyframes shake {
        0%, 100% { transform: translateX(0); }
        20% { transform: translateX(-5px); }
        40% { transform: translateX(5px); }
        60% { transform: translateX(-3px); }
        80% { transform: translateX(2px); }
      }
      button.shake {
        animation: shake 0.4s cubic-bezier(0.4, 0, 0.2, 1);
      }
    </style>
  </head>
  <body>
    <form id="form">
      <header>
        <div id="title">
          <!-- The bloom (docs/_static/leika.svg); isolation keeps its
               screen blending the same on either theme's card. -->
          <svg viewBox="2.5 0 357 357" aria-hidden="true">
            <defs>
              <path id="p0" d="M180.955 194.727C210.082 194.727 233.694 151.136 233.694 97.3637C233.694 43.5912 210.082 6.10352e-05 180.955 6.10352e-05C151.828 6.10352e-05 128.216 43.5912 128.216 97.3637C128.216 151.136 151.828 194.727 180.955 194.727Z"/>
              <path id="p1" d="M166.902 186.614C181.465 211.838 231.022 210.491 277.59 183.605C324.159 156.719 350.104 114.474 335.54 89.25C320.977 64.0255 271.42 65.3726 224.852 92.2588C178.283 119.145 152.338 161.389 166.902 186.614Z"/>
              <path id="p2" d="M166.902 170.386C152.338 195.611 178.283 237.855 224.852 264.741C271.42 291.627 320.977 292.975 335.54 267.75C350.104 242.526 324.159 200.281 277.59 173.395C231.022 146.509 181.465 145.162 166.902 170.386Z"/>
              <path id="p3" d="M180.955 162.273C151.828 162.273 128.216 205.864 128.216 259.636C128.216 313.409 151.828 357 180.955 357C210.082 357 233.694 313.409 233.694 259.636C233.694 205.864 210.082 162.273 180.955 162.273Z"/>
              <path id="p4" d="M195.008 170.386C180.445 145.162 130.888 146.509 84.3195 173.395C37.7512 200.282 11.8061 242.526 26.3694 267.75C40.9328 292.975 90.4898 291.628 137.058 264.741C183.626 237.855 209.572 195.611 195.008 170.386Z"/>
              <path id="p5" d="M195.008 186.614C209.571 161.389 183.626 119.145 137.058 92.2588C90.4897 65.3726 40.9327 64.0255 26.3693 89.25C11.8059 114.474 37.7511 156.719 84.3194 183.605C130.888 210.491 180.445 211.838 195.008 186.614Z"/>
            </defs>
            <g style="isolation:isolate">
              <use href="#p0" fill="#FF2D1F" style="mix-blend-mode:screen"/>
              <use href="#p1" fill="#22E06A" style="mix-blend-mode:screen"/>
              <use href="#p2" fill="#3B82FF" style="mix-blend-mode:screen"/>
              <use href="#p3" fill="#FF2D1F" style="mix-blend-mode:screen"/>
              <use href="#p4" fill="#22E06A" style="mix-blend-mode:screen"/>
              <use href="#p5" fill="#3B82FF" style="mix-blend-mode:screen"/>
            </g>
          </svg>
          leika
        </div>
        <p id="description">This dashboard is password protected.</p>
      </header>
      <div id="content">
        <input
          id="password"
          type="password"
          placeholder="Password"
          autocomplete="current-password"
          autofocus
        />
        <button type="submit">Unlock</button>
      </div>
    </form>
    <script>
      document.getElementById("form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const password = document.getElementById("password").value;
        const response = await fetch("__AUTH_PATH__", {
          headers: { "__PASSWORD_HEADER__": encodeURIComponent(password) },
        });
        if (response.status === 204) {
          location.reload();
        } else {
          const button = document.querySelector("button");
          // Restart the animation even when it is already mid-shake.
          button.classList.remove("shake");
          void button.offsetWidth;
          button.classList.add("shake");
        }
      });
    </script>
  </body>
</html>
""".replace("__FONT_PATH__", FONT_PATH)
    .replace("__WORDMARK_FONT_PATH__", WORDMARK_FONT_PATH)
    .replace("__AUTH_PATH__", AUTH_PATH)
    .replace("__PASSWORD_HEADER__", PASSWORD_HEADER)
    .encode()
)
