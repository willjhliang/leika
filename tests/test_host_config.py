from __future__ import annotations

import json
import os
import socket
from pathlib import Path

import pytest
from websockets.exceptions import InvalidStatus

import leika
import leika._client_autobuild
from leika._transport._http_security import _configured_allowed_hosts

from .serving import http_get, ws_connect

BAD_HOSTS = [
    *("", " ", "*", "*.example", "foo bar", "foo\x00bar", "under_score.example", 1),
    *("example.com" + tail for tail in (":8080", "/path", "?query", "#fragment", ",evil.example")),
    "http://dashboard.example",
]


def _write_config(payload: str) -> Path:
    path = Path(os.environ["XDG_CONFIG_HOME"]) / "leika" / "allowed_hosts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload)
    return path


def test_hosts_are_canonicalized_from_arguments_or_the_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _configured_allowed_hosts(None) == frozenset()
    assert _configured_allowed_hosts(("Example.COM", "example.com.", "FD7A::1")) == frozenset(
        {"example.com", "fd7a::1"}
    )
    with pytest.raises(TypeError, match="not one string"):
        _configured_allowed_hosts("example.com")
    # Without XDG_CONFIG_HOME the config lives in ~/.config.
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / ".config/leika/allowed_hosts.json"
    path.parent.mkdir(parents=True)
    path.write_text('["Dashboard.Example.", "dashboard.example", "100.64.0.1", "fd7a:115c::1"]')
    assert _configured_allowed_hosts(None) == {"dashboard.example", "100.64.0.1", "fd7a:115c::1"}
    # Explicit hosts replace even an invalid configuration.
    path.write_text("{broken")
    assert _configured_allowed_hosts([]) == frozenset()
    assert _configured_allowed_hosts(["explicit.example"]) == frozenset({"explicit.example"})


@pytest.mark.parametrize("host", BAD_HOSTS)
def test_malformed_host_names_are_rejected(host: str) -> None:
    with pytest.raises(ValueError, match="Invalid allowed host"):
        _configured_allowed_hosts([host])


@pytest.mark.parametrize(
    "payload",
    ["{broken", "null", '"dashboard.example"', '{"allowed_hosts": []}', '["*.example"]', "[1]"],
)
def test_bad_config_fails_before_client_build(
    payload: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_config(payload)
    monkeypatch.setattr(
        leika._client_autobuild,
        "ensure_client_is_built",
        lambda: pytest.fail("invalid host configuration must fail before client build"),
    )
    with pytest.raises(ValueError, match="allowed_hosts.json"):
        leika.Server(host="127.0.0.1", port=0)


def test_unreadable_or_relative_config_reports_its_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    _write_config(json.dumps(["ok.example"])).write_bytes(b"\xff")
    with pytest.raises(ValueError, match="allowed_hosts.json"):
        _configured_allowed_hosts(None)

    def denied(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(ValueError, match="allowed_hosts.json.*denied"):
        _configured_allowed_hosts(None)
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative-config")
    with pytest.raises(ValueError, match="absolute path"):
        _configured_allowed_hosts(None)


def test_persistent_names_work_for_http_and_websockets_without_daemon() -> None:
    # No discovery subprocess or DNS lookup, as when a VPN starts after the
    # server: the socket goes to localhost under the browser's host name.
    _write_config('["dashboard", "dashboard.tailnet.ts.net"]')
    with leika.Server(host="127.0.0.1", port=0, verbose=False) as server:
        for host in ["localhost", "dashboard", "dashboard.tailnet.ts.net", "unlisted.example"]:
            status = http_get(server.port, "/", {"Host": f"{host}:{server.port}"})[0]
            assert status == (403 if host == "unlisted.example" else 200)
        # A refused websocket leaves the server healthy for the next.
        for origin in ["http://unlisted.example", f"http://dashboard:{server.port}"]:
            with socket.create_connection(("127.0.0.1", server.port), timeout=5) as sock:
                url = f"ws://dashboard:{server.port}"
                if origin == "http://unlisted.example":
                    with pytest.raises(InvalidStatus) as rejected:
                        ws_connect(url, sock=sock, origin=origin)
                    assert rejected.value.response.status_code == 403
                else:
                    with ws_connect(url, sock=sock, origin=origin):
                        pass
