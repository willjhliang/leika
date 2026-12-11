"""Share tunnels: a Cloudflare quick tunnel (``cloudflared``) to the local server.

The tunnel is an outbound connection, so it works behind NATs and firewalls,
and its TLS edge upgrades the client's websocket to ``wss://``. The server
refuses to share without a password; see ``leika.Server(share=True)``.
"""

from __future__ import annotations

import atexit
import contextlib
import re
import shutil
import subprocess
import threading
from collections import deque

_SHARE_URL_PATTERN = re.compile(
    r"(?<![a-z0-9.-])https://[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.trycloudflare\.com"
    r"(?![a-z0-9.-])",
    re.IGNORECASE,
)

_PROCESS_STOP_TIMEOUT_SECONDS = 5.0
# A cloudflared that exits this soon after printing its URL never served it.
_STARTUP_STABILITY_SECONDS = 0.05

_INSTALL_HINT = (
    "cloudflared was not found on the PATH. Install it with `brew install"
    " cloudflared` (macOS) or see"
    " https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
)


class ShareTunnelError(RuntimeError):
    """Raised when a share tunnel cannot be established."""


def find_share_url(line: str) -> str | None:
    """Extract a quick-tunnel URL from one line of cloudflared output."""
    match = _SHARE_URL_PATTERN.search(line)
    if match is None:
        return None
    url = match.group(0).lower()
    # cloudflared's own registration endpoint, not a tunnel.
    return None if url == "https://api.trycloudflare.com" else url


class CloudflaredTunnel:
    """A ``cloudflared`` quick tunnel to ``local_port``, started once."""

    def __init__(self, local_port: int) -> None:
        self._local_port = local_port
        self._process: subprocess.Popen | None = None
        self._closed = False
        self._state_lock = threading.Lock()
        self._url: str | None = None
        self._url_event = threading.Event()
        # cloudflared's own output is the only useful diagnostic of a failure.
        self._recent_lines: deque[str] = deque(maxlen=20)

    @property
    def url(self) -> str | None:
        """Public URL, or None before the tunnel is established and after it ends."""
        with self._state_lock:
            return self._url

    def start(self, timeout: float = 20.0) -> str:
        """Open the tunnel and block until its public URL is known.

        Raises :class:`ShareTunnelError` if cloudflared is missing, exits
        early, or produces no URL within ``timeout`` seconds.
        """
        binary = shutil.which("cloudflared")
        if binary is None:
            raise ShareTunnelError(_INSTALL_HINT)
        try:
            process = subprocess.Popen(
                [
                    binary,
                    "tunnel",
                    "--url",
                    f"http://127.0.0.1:{self._local_port}",
                    "--no-autoupdate",
                ],
                stdout=subprocess.PIPE,
                # cloudflared logs its URL to stderr; one reader sees both streams.
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            )
        except OSError as error:
            raise ShareTunnelError(f"Failed to start cloudflared: {error}") from error
        self._process = process
        # The child would otherwise outlive a program that never calls close().
        atexit.register(self.close)
        threading.Thread(target=self._read_output, args=(process,), daemon=True).start()

        if self._url_event.wait(timeout):
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=_STARTUP_STABILITY_SECONDS)
        with self._state_lock:
            url = self._url if process.poll() is None else None
            output = "".join(self._recent_lines).strip()
        if url is None:
            self.close()
            raise ShareTunnelError(
                f"cloudflared did not report a tunnel URL. Recent output:\n{output}"
            )
        return url

    def _read_output(self, process: subprocess.Popen) -> None:
        assert process.stdout is not None
        for line in process.stdout:
            url = find_share_url(line)
            with self._state_lock:
                self._recent_lines.append(line)
                if not self._closed and self._url is None and url is not None:
                    self._url = url
                    self._url_event.set()
        # EOF means the URL is dead. close() may already own the termination.
        with self._state_lock:
            owns_process = self._process is process
            if owns_process:
                self._process = None
                self._url = None
            self._url_event.set()
        if owns_process:
            _terminate(process)

    def close(self) -> None:
        """Tear the tunnel down. The public URL stops working immediately."""
        atexit.unregister(self.close)
        with self._state_lock:
            self._closed = True
            process, self._process = self._process, None
            self._url = None
            self._url_event.set()
        if process is not None:
            _terminate(process)


def _terminate(process: subprocess.Popen) -> None:
    """Terminate one child, killing it if that times out; every wait is bounded."""
    if process.poll() is not None:
        return
    with contextlib.suppress(OSError):
        process.terminate()
    try:
        process.wait(timeout=_PROCESS_STOP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=_PROCESS_STOP_TIMEOUT_SECONDS)
