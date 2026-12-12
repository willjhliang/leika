"""Password gate for every HTTP request and websocket handshake.

The ``websockets`` handshake hook parses only GET requests, so the login page
sends the password in a header via ``fetch`` and receives a session cookie,
which the browser then sends with every request, the websocket included.
"""

from __future__ import annotations

import base64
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
            self._password_bytes = password.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("password must contain valid Unicode.") from error
        if not self._password_bytes:
            raise ValueError("password must not be empty.")
        if len(self._password_bytes) > MAX_PASSWORD_BYTES:
            raise ValueError("password must be at most 1024 UTF-8 bytes.")
        self._session_token = secrets.token_urlsafe(32)
        self._failure_times: deque[float] = deque(maxlen=MAX_PASSWORD_FAILURES)

    def process(self, request: Request, *, secure: bool = False) -> Response | None:
        """Check one request. ``None`` means authenticated: let it through."""
        if request.path.partition("?")[0] == AUTH_PATH:
            if self._throttled():
                return _plain(http.HTTPStatus.TOO_MANY_REQUESTS)
            if not self._password_matches(request):
                return _plain(http.HTTPStatus.FORBIDDEN)
            cookie = f"{COOKIE_NAME}={self._session_token}; Path=/; HttpOnly; SameSite=Lax"
            # Only over TLS (a tunnel): over plain http://localhost it strands the cookie.
            if secure:
                cookie += "; Secure"
            return response(http.HTTPStatus.NO_CONTENT, b"", {"Set-Cookie": cookie})
        if self._authenticated(request):
            return None
        if is_websocket_upgrade(request):
            # Refused at the handshake, before any connection accounting.
            return _plain(http.HTTPStatus.UNAUTHORIZED)
        return response(
            http.HTTPStatus.UNAUTHORIZED, _LOGIN_PAGE, {"Content-Type": "text/html; charset=utf-8"}
        )

    def _authenticated(self, request: Request) -> bool:
        cookie: SimpleCookie = SimpleCookie()
        try:
            # A client may fold cookies into several headers.
            for header_value in request.headers.get_all("Cookie"):
                cookie.load(header_value)
        except CookieError:
            return False
        session = cookie.get(COOKIE_NAME)
        if session is not None and session.value.isascii():
            if compare_digest(session.value, self._session_token):
                return True
        return self._password_matches(request)

    def _password_matches(self, request: Request) -> bool:
        headers = request.headers.get_all(PASSWORD_HEADER)
        # No header is anonymous browsing, not a guess; duplicates are malformed.
        if len(headers) != 1 or len(headers[0]) > MAX_PASSWORD_HEADER_CHARS or self._throttled():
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


def _font_url(name: str) -> str:
    """A latin subset of one of the client's faces, as a ``data:`` URL.

    The client's own fonts sit behind the gate, so the login page carries
    these inline: nothing it draws waits on, or shifts for, another request.
    """
    data = (Path(__file__).resolve().parent / name).read_bytes()
    return "data:font/woff2;base64," + base64.b64encode(data).decode()


# Self-contained, its fonts included, since no client asset is reachable
# before login, but it mirrors the client: the tokens are `index.css`'s light
# and `.dark` values, the input and button transcribe the field and the
# filled button (`components/ui/surface.ts`, `button.tsx`) with the app's focus
# ring and squircle corners, and a stored `darkMode` setting outranks the OS
# preference, as in the app.
_LOGIN_PAGE = (
    """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <!-- Replaced below once the scheme is known. -->
    <meta name="theme-color" content="#f8f8f8" />
    <!-- Nothing paints before the script after the form, so the form never
         grows on screen: Chrome unblocks as the target arrives, not its end. -->
    <link rel="expect" href="#unlock" blocking="render" />
    <title>leika</title>
    <style>
      @font-face {
        font-family: "Geist Variable";
        font-display: swap;
        font-weight: 100 900;
        src: url(__FONT_URL__) format("woff2-variations");
      }
      @font-face {
        font-family: "Almarai";
        font-display: swap;
        font-weight: 400;
        src: url(__WORDMARK_FONT_URL__) format("woff2");
      }
      :root {
        --background: #f8f8f8;
        --foreground: oklch(0.145 0 0);
        --card: #ffffff;
        --primary: oklch(0.205 0 0);
        --primary-foreground: oklch(0.985 0 0);
        --muted-foreground: oklch(0.55 0 0);
        --destructive: oklch(0.577 0.245 27.325);
        --ring: oklch(0.556 0 0);
        --leika-corner-scale: 1;
        --radius: calc(0.375rem * var(--leika-corner-scale));
        --leika-panel-radius: calc(0.7rem * var(--leika-corner-scale));
        --leika-field: #ffffff;
        --leika-field-edge: 11%;
        --leika-field-edge-hover: 20%;
      }
      .dark {
        --background: #1c1c1d;
        --foreground: oklch(0.985 0 0);
        --card: #252527;
        --primary: oklch(0.922 0 0);
        --primary-foreground: oklch(0.205 0 0);
        --muted-foreground: oklch(0.708 0 0);
        --destructive: oklch(0.704 0.191 22.216);
        --ring: oklch(0.708 0 0);
        --leika-field: oklch(1 0 0 / 4.5%);
        --leika-field-edge: 14%;
        --leika-field-edge-hover: 24%;
      }
      /* Squircle corners, at the scaled radii, where the browser draws them. */
      @supports (corner-shape: squircle) {
        :root {
          --leika-corner-scale: 1.8;
        }
      }
      *,
      ::before,
      ::after {
        corner-shape: squircle;
      }
      /* The card sits where it rests centered, anchored by its top, so a
         refusal's message grows it downward and nothing above the message
         moves; 5.75rem is half its resting height. */
      body {
        margin: 0;
        min-height: 100vh;
        box-sizing: border-box;
        padding: max(1rem, calc(50vh - 5.75rem)) 0 1rem;
        display: grid;
        justify-items: center;
        align-content: start;
        background: var(--background);
        color: var(--foreground);
        font-family: "Geist Variable", sans-serif;
        font-size: 0.8125rem;
        font-weight: 300;
        line-height: 1.4285714;
      }
      /* A card on the window chrome, ringed and shadowed like the app's
         dialogs. */
      form {
        width: min(20rem, calc(100vw - 2rem));
        box-sizing: border-box;
        display: grid;
        gap: 1rem;
        padding: 1rem;
        background: var(--card);
        border-radius: var(--leika-panel-radius);
        box-shadow:
          0 0 0 1px color-mix(in oklab, var(--foreground) 10%, transparent),
          0 0 8px oklch(0 0 0 / 0.16);
      }
      header {
        display: grid;
        gap: 0.25rem;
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
        display: grid;
        gap: 0.75rem;
      }
      input,
      button {
        box-sizing: border-box;
        height: 2rem;
        padding: 0 0.625rem;
        border-radius: var(--radius);
        font: inherit;
        outline: none;
        transition-property: color, background-color, border-color, transform;
        transition-duration: 0.15s;
        transition-timing-function: cubic-bezier(0.4, 0, 0.2, 1);
      }
      /* The app's one focus ring, outside the control. */
      input:focus-visible,
      button:focus-visible {
        outline: 2px solid var(--ring);
        outline-offset: 1px;
      }
      input {
        width: 100%;
        border: 1px solid
          color-mix(in oklab, var(--card), var(--foreground) var(--leika-field-edge));
        background: var(--leika-field) padding-box;
        color: inherit;
      }
      input:hover {
        border-color: color-mix(
          in oklab,
          var(--card),
          var(--foreground) var(--leika-field-edge-hover)
        );
      }
      input::placeholder {
        color: var(--muted-foreground);
      }
      input[aria-invalid="true"] {
        border-color: var(--destructive);
      }
      /* Mobile browsers zoom into a field set below 16px when it takes focus. */
      @media (pointer: coarse) {
        input {
          font-size: 16px;
        }
      }
      #error {
        margin: 0;
        color: var(--destructive);
      }
      button {
        border: 1px solid transparent;
        background: var(--primary);
        color: var(--primary-foreground);
        font-weight: 400;
        user-select: none;
      }
      button:hover {
        background: color-mix(in oklab, var(--primary) 80%, transparent);
      }
      button:active {
        transform: translateY(1px);
      }
      /* A refusal shakes the button, decaying like a headshake; under reduced
         motion its message says so alone. */
      @keyframes shake {
        0%, 100% { transform: translateX(0); }
        20% { transform: translateX(-5px); }
        40% { transform: translateX(5px); }
        60% { transform: translateX(-3px); }
        80% { transform: translateX(2px); }
      }
      @media (prefers-reduced-motion: no-preference) {
        button.shake {
          animation: shake 0.4s cubic-bezier(0.4, 0, 0.2, 1);
        }
      }
    </style>
    <script>
      // Before the first paint, resolved as the app resolves it.
      (() => {
        const root = document.documentElement;
        let dark = matchMedia("(prefers-color-scheme: dark)").matches;
        try {
          const stored = JSON.parse(localStorage.getItem("leika.settings.v4"));
          if (stored && typeof stored.darkMode === "boolean") dark = stored.darkMode;
        } catch {}
        root.classList.toggle("dark", dark);
        root.style.colorScheme = dark ? "dark" : "light";
        // Tints the browser's own chrome to continue the page, as the app does.
        document.querySelector('meta[name="theme-color"]').content = getComputedStyle(root)
          .getPropertyValue("--background")
          .trim();
        // Decoded while the rest arrives, the faces are ready by the first paint.
        document.fonts.forEach((face) => face.load());
      })();
    </script>
  </head>
  <body>
    <form id="form">
      <header>
        <div id="title">
          <!-- The bloom (docs/_static/leika.svg): one petal turned six ways;
               isolation keeps its screen blending the same on either card. -->
          <svg viewBox="2.5 0 357 357" aria-hidden="true">
            <defs>
              <path id="petal" d="M180.955 194.727C210.082 194.727 233.694 151.136 233.694 97.3637C233.694 43.5912 210.082 6.10352e-05 180.955 6.10352e-05C151.828 6.10352e-05 128.216 43.5912 128.216 97.3637C128.216 151.136 151.828 194.727 180.955 194.727Z"/>
            </defs>
            <g style="isolation:isolate">
              <use href="#petal" fill="#FF2D1F" style="mix-blend-mode:screen"/>
              <use href="#petal" fill="#22E06A" style="mix-blend-mode:screen" transform="rotate(60 180.955 178.5)"/>
              <use href="#petal" fill="#3B82FF" style="mix-blend-mode:screen" transform="rotate(120 180.955 178.5)"/>
              <use href="#petal" fill="#FF2D1F" style="mix-blend-mode:screen" transform="rotate(180 180.955 178.5)"/>
              <use href="#petal" fill="#22E06A" style="mix-blend-mode:screen" transform="rotate(240 180.955 178.5)"/>
              <use href="#petal" fill="#3B82FF" style="mix-blend-mode:screen" transform="rotate(300 180.955 178.5)"/>
            </g>
          </svg>
          leika
        </div>
        <p id="description">This dashboard is password protected.</p>
      </header>
      <div id="content">
        <input
          id="password"
          name="password"
          type="password"
          aria-label="Password"
          aria-describedby="error"
          placeholder="Password"
          autocomplete="current-password"
          autofocus
        />
        <p id="error" role="alert" hidden></p>
        <button type="submit">Unlock</button>
      </div>
    </form>
    <script id="unlock">
      const form = document.getElementById("form");
      const field = document.getElementById("password");
      const error = document.getElementById("error");
      const button = form.querySelector("button");
      // Any other answer, or none, means the server is out of reach.
      const refusals = {
        403: "Wrong password. Try again.",
        429: "Too many attempts. Wait a minute, then try again.",
      };
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        // A disabled default button also keeps Enter from submitting again.
        button.disabled = true;
        button.textContent = "Unlocking…";
        let status = 0;
        try {
          const response = await fetch("__AUTH_PATH__", {
            headers: { "__PASSWORD_HEADER__": encodeURIComponent(field.value) },
          });
          status = response.status;
        } catch {}
        if (status === 204) {
          location.reload();
          return;
        }
        button.disabled = false;
        button.textContent = "Unlock";
        error.textContent =
          refusals[status] ?? "Cannot reach the server. Check the connection and try again.";
        error.hidden = false;
        field.setAttribute("aria-invalid", "true");
        field.select();
        // Restart the animation even when it is already mid-shake.
        button.classList.remove("shake");
        void button.offsetWidth;
        button.classList.add("shake");
      });
    </script>
  </body>
</html>
""".replace("__FONT_URL__", _font_url("geist-latin-wght-normal.woff2"))
    .replace("__WORDMARK_FONT_URL__", _font_url("almarai-latin-400.woff2"))
    .replace("__AUTH_PATH__", AUTH_PATH)
    .replace("__PASSWORD_HEADER__", PASSWORD_HEADER)
    .encode()
)
