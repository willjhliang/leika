from __future__ import annotations

import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import leika
import leika._server
import leika._share
from leika._share import CloudflaredTunnel, ShareTunnelError, find_share_url
from leika._transport._auth import PASSWORD_HEADER

from .serving import http_get


def _fake_cloudflared(monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    """Run ``body`` as cloudflared, after checking the command line."""
    original_popen = subprocess.Popen

    def launch(command, **kwargs):
        assert command == [
            "/bin/cloudflared",
            *("tunnel", "--url", "http://127.0.0.1:1234", "--no-autoupdate"),
        ]
        return original_popen([sys.executable, "-u", "-c", "import sys\n" + body], **kwargs)

    monkeypatch.setattr(leika._share.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(leika._share.subprocess, "Popen", launch)


def _banner(url: str) -> str:
    return f'print("INF {url}", file=sys.stderr, flush=True)\n'


@pytest.fixture
def fake_tunnels(monkeypatch: pytest.MonkeyPatch) -> list:
    """Replace cloudflared in ``Server`` with tunnels that record their use."""
    tunnels = []

    class FakeTunnel:
        def __init__(self, local_port: int) -> None:
            self.url: str | None = None
            self.events: list[str] = []
            tunnels.append(self)

        def start(self) -> str:
            self.events.append("start")
            self.url = "https://fake.trycloudflare.com"
            return self.url

        def close(self) -> None:
            self.events.append("close")
            self.url = None

    monkeypatch.setattr(leika._server, "CloudflaredTunnel", FakeTunnel)
    return tunnels


@pytest.mark.parametrize(
    ("line", "url"),
    [
        (
            "2026-07-31T00:00:00Z INF |  Your quick Tunnel has been created!  Visit it at:"
            "  https://alfa-bravo-charlie-delta.trycloudflare.com  |",
            "https://alfa-bravo-charlie-delta.trycloudflare.com",
        ),
        ("HTTPS://LEIKA-TEST.TRYCLOUDFLARE.COM", "https://leika-test.trycloudflare.com"),
        ("INF Requesting new quick Tunnel on trycloudflare.com...", None),
        # The registration API is a trycloudflare.com URL too; it is not a tunnel.
        ("POST https://api.trycloudflare.com/tunnel", None),
        ("POST HTTPS://API.TRYCLOUDFLARE.COM/tunnel", None),
    ],
)
def test_share_url_is_read_from_cloudflared_banner(line: str, url: str | None) -> None:
    assert find_share_url(line) == url


def test_missing_or_unstartable_binary_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leika._share.shutil, "which", lambda _: None)
    with pytest.raises(ShareTunnelError, match="brew install cloudflared"):
        CloudflaredTunnel(1234).start(timeout=1)

    def fail(*args, **kwargs):
        raise OSError("cannot execute")

    monkeypatch.setattr(leika._share.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(leika._share.subprocess, "Popen", fail)
    with pytest.raises(ShareTunnelError, match="cannot execute"):
        CloudflaredTunnel(1234).start(timeout=1)


def test_tunnel_reports_url_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_cloudflared(
        monkeypatch,
        'print("INF Requesting new quick Tunnel on trycloudflare.com...", file=sys.stderr)\n'
        + _banner("https://leika-test.trycloudflare.com")
        + "import time; time.sleep(30)\n",
    )
    tunnel = CloudflaredTunnel(1234)
    try:
        assert tunnel.start(timeout=10) == tunnel.url == "https://leika-test.trycloudflare.com"
    finally:
        tunnel.close()
    assert tunnel.url is None


def test_early_exit_surfaces_cloudflared_output(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_cloudflared(
        monkeypatch,
        'print("ERR failed to request quick tunnel", file=sys.stderr, flush=True)\n'
        "raise SystemExit(1)\n",
    )
    # cloudflared's own words are the only diagnostic, and waiting out the
    # timeout would be worse.
    start = time.monotonic()
    with pytest.raises(ShareTunnelError, match="failed to request quick tunnel"):
        CloudflaredTunnel(1234).start(timeout=30)
    assert time.monotonic() - start < 10


def test_banner_followed_by_exit_is_not_published_as_a_live_tunnel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The fake's interpreter teardown can outlast the 50 ms stability window
    # under load, so the window spans the timeout; the wait still returns as
    # soon as the child exits.
    monkeypatch.setattr(leika._share, "_STARTUP_STABILITY_SECONDS", 2.0)
    _fake_cloudflared(monkeypatch, _banner("https://already-dead.trycloudflare.com"))
    tunnel = CloudflaredTunnel(1234)
    with pytest.raises(ShareTunnelError):
        tunnel.start(timeout=2)
    assert tunnel.url is None


def test_share_requires_and_generates_a_password(fake_tunnels: list) -> None:
    server = leika.Server(host="127.0.0.1", port=0, verbose=False, share=True)
    try:
        (tunnel,) = fake_tunnels
        assert server.share_url == "https://fake.trycloudflare.com"
        # The property follows the tunnel's liveness, as after cloudflared exits.
        tunnel.url = None
        assert server.share_url is None
        # A public URL without a password would be an open door.
        assert server.password
        assert http_get(server.port, "/")[0] == 401
        assert http_get(server.port, "/", {PASSWORD_HEADER: server.password})[0] == 200
    finally:
        server.stop()
    assert tunnel.events == ["start", "close"]


def test_constructor_failure_after_tunnel_start_closes_the_tunnel(
    monkeypatch: pytest.MonkeyPatch, fake_tunnels: list
) -> None:
    def fail_trust(self: object, host: str) -> None:
        raise RuntimeError("late share failure")

    monkeypatch.setattr(leika._server.WebsockServer, "trust_proxy_host", fail_trust)
    with pytest.raises(RuntimeError, match="late share failure"):
        leika.Server(host="127.0.0.1", port=0, verbose=False, share=True)
    assert fake_tunnels[0].events == ["start", "close"]


def test_share_refuses_a_non_loopback_bind() -> None:
    """0.0.0.0 would open a second, unencrypted way in beside the tunnel."""
    with pytest.raises(ValueError, match="unencrypted HTTP"):
        leika.Server(port=0, verbose=False, share=True)


class _Process:
    """A child that stops when terminated, or never stops if ``stuck``, counting calls."""

    def __init__(self, stuck: bool = False) -> None:
        self.stuck, self.stopped, self.killed = stuck, False, False
        self.terminate_calls = self.wait_calls = 0
        self.lock = threading.Lock()

    def poll(self):
        return 0 if self.stopped else None

    def terminate(self) -> None:
        with self.lock:
            self.terminate_calls += 1
            self.stopped = not self.stuck

    def kill(self) -> None:
        self.killed = True

    def wait(self, timeout=None):
        with self.lock:
            self.wait_calls += 1
        if self.stuck:
            assert timeout == 0.01
            raise subprocess.TimeoutExpired("cloudflared", timeout)
        return 0


def test_concurrent_close_takes_process_ownership_once() -> None:
    process = _Process()
    tunnel = CloudflaredTunnel(1234)
    tunnel._process = process  # type: ignore[assignment]
    threads = [threading.Thread(target=tunnel.close) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=1)
    assert all(not thread.is_alive() for thread in threads)
    assert (process.terminate_calls, process.wait_calls) == (1, 1)


def test_reader_start_failure_closes_cloudflared(monkeypatch: pytest.MonkeyPatch) -> None:
    process = _Process()
    monkeypatch.setattr(leika._share.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(leika._share.subprocess, "Popen", lambda *args, **kwargs: process)
    tunnel = CloudflaredTunnel(1234)

    class Unstartable(threading.Thread):
        def start(self) -> None:
            raise RuntimeError("can't start new thread")

    monkeypatch.setattr(leika._share, "threading", SimpleNamespace(Thread=Unstartable))
    with pytest.raises(ShareTunnelError, match="can't start new thread"):
        tunnel.start(timeout=1)
    assert (process.terminate_calls, tunnel.url) == (1, None)


def test_process_cleanup_is_bounded_and_escalates_to_kill(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leika._share, "_PROCESS_STOP_TIMEOUT_SECONDS", 0.01)
    process = _Process(stuck=True)
    leika._share._terminate(process)  # type: ignore[arg-type]
    assert (process.killed, process.wait_calls) == (True, 2)


def test_late_reader_output_cannot_restore_url_after_close() -> None:
    release = threading.Event()

    def output():
        release.wait(1)
        yield "INF https://late.trycloudflare.com\n"

    process = _Process()
    process.stdout = output()  # type: ignore[attr-defined]
    tunnel = CloudflaredTunnel(1234)
    tunnel._process = process  # type: ignore[assignment]
    reader = threading.Thread(target=tunnel._read_output, args=(process,))
    reader.start()
    tunnel.close()
    release.set()
    reader.join(timeout=1)
    assert not reader.is_alive() and tunnel.url is None
