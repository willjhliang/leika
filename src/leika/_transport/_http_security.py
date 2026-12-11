"""Which browser endpoints may reach the server, and the headers every response carries."""

from __future__ import annotations

import http
import ipaddress
import json
import os
import re
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlsplit

from websockets import Headers
from websockets.http11 import Request, Response

Origin = tuple[str, str, int]
"""``(scheme, canonical host, port)``."""

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    # Keeps another LAN origin from embedding passwordless media through
    # no-CORS element loads; same-origin use and top-level navigation still work.
    "Cross-Origin-Resource-Policy": "same-origin",
}
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def response(
    status: http.HTTPStatus, body: bytes = b"", headers: dict[str, str] | None = None
) -> Response:
    """An HTTP response; the handshake hook sends its status, headers and body."""
    return Response(status, status.phrase, Headers(headers or {}), body)


def is_websocket_upgrade(request: Request) -> bool:
    upgrades = request.headers.get_all("Upgrade")
    return len(upgrades) == 1 and upgrades[0].lower() == "websocket"


def _ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _canonical_hostname(host: str) -> str | None:
    """Normalize one DNS name or IP address, rejecting any other authority syntax."""
    if (
        not host
        or host != host.strip()
        or any(ord(c) < 33 or ord(c) == 127 or c in "/?#@,[]*" for c in host)
    ):
        return None
    candidate = host.removesuffix(".").replace("%25", "%")
    address = _ip(candidate)
    if address is not None:
        return str(address).lower()
    if ":" in candidate or "%" in candidate:
        return None
    try:
        name = candidate.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    if not name or len(name) > 253:
        return None
    if not all(_DNS_LABEL.fullmatch(label) for label in name.split(".")):
        return None
    return name


def url_host(host: str) -> str:
    """A canonical host as a URL writes it: IPv6 in brackets, its zone escaped."""
    return f"[{host.replace('%', '%25')}]" if ":" in host else host


def _is_loopback_host(host: str) -> bool:
    address = _ip(host)
    return host == "localhost" or (address is not None and address.is_loopback)


def _parse_authority(authority: str, scheme: str) -> Origin | None:
    """Parse a bare ``host[:port]`` authority into a comparable origin."""
    if not authority or any(c.isspace() or c in ",/?#@" for c in authority):
        return None
    if authority.count(":") > 1 and not authority.startswith("["):
        return None
    try:
        parsed = urlsplit(f"{scheme}://{authority}")
        port = parsed.port
    except ValueError:
        return None
    host = _canonical_hostname(parsed.hostname or "")
    if host is None:
        return None
    return scheme, host, port if port is not None else (443 if scheme == "https" else 80)


def _parse_origin(origin: str) -> Origin | None:
    """Parse a browser ``Origin``, rejecting opaque and malformed values."""
    scheme, separator, authority = origin.partition("://")
    scheme = scheme.lower()
    if not separator or scheme not in ("http", "https"):
        return None
    return _parse_authority(authority, scheme)


def _normalize_allowed_hosts(hosts: Sequence[str]) -> frozenset[str]:
    if isinstance(hosts, str):
        raise TypeError("allowed_hosts must be a sequence of host names, not one string.")
    normalized = set()
    for host in hosts:
        canonical = _canonical_hostname(host) if isinstance(host, str) else None
        if canonical is None:
            raise ValueError(f"Invalid allowed host: {host!r}.")
        normalized.add(canonical)
    return frozenset(normalized)


def _configured_allowed_hosts(hosts: Sequence[str] | None) -> frozenset[str]:
    """``hosts``, or else the user's ``leika/allowed_hosts.json`` config.

    A missing file adds no names; an unreadable or invalid one fails startup
    rather than silently dropping the operator's configuration.
    """
    if hosts is not None:
        return _normalize_allowed_hosts(hosts)
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    if not base.is_absolute():
        raise ValueError("XDG_CONFIG_HOME must be an absolute path.")
    path = base / "leika" / "allowed_hosts.json"
    try:
        payload = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return frozenset()
    except (OSError, UnicodeError) as error:
        raise ValueError(f"Cannot read Leika allowed hosts from {path}: {error}") from error
    try:
        values = json.loads(payload)
        if not isinstance(values, list):
            raise TypeError("expected a JSON array of hostnames")
        return _normalize_allowed_hosts(values)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid Leika allowed hosts in {path}: {error}") from error


def _single_value(headers: Headers, name: str) -> str | None:
    """A header sent once with one value, as a trusted proxy sends it."""
    values = headers.get_all(name)
    if len(values) != 1 or "," in values[0]:
        return None
    return values[0].strip() or None


class HttpRequestPolicy:
    """Which Host and Origin a request may carry, and the headers every response gets."""

    def __init__(
        self, bind_host: str, allowed_hosts: frozenset[str], *, allow_embedding: bool
    ) -> None:
        self._bind_host = _canonical_hostname(bind_host)
        self._allowed_hosts = allowed_hosts
        self._allow_embedding = allow_embedding
        # Replaced, never mutated, so requests read it without a lock.
        self._trusted_proxy_hosts: frozenset[str] = frozenset()

    def trust_proxy_host(self, host: str) -> None:
        """Accept TLS-forwarding headers from this one exact proxy hostname."""
        canonical = _canonical_hostname(host)
        if canonical is None:
            raise ValueError(f"Invalid trusted proxy host: {host!r}.")
        self._trusted_proxy_hosts = self._trusted_proxy_hosts | {canonical}

    def origin(self, request: Request) -> Origin | None:
        """The browser-visible origin of an acceptable request, or None to refuse it.

        Every request passes here: it is the DNS-rebinding and cross-site
        websocket boundary.
        """
        hosts = request.headers.get_all("Host")
        direct = _parse_authority(hosts[0], "http") if len(hosts) == 1 else None
        if direct is None:
            return None
        if "X-Forwarded-Proto" in request.headers or "X-Forwarded-Host" in request.headers:
            effective = self._forwarded_origin(request.headers, direct[1])
        else:
            effective = direct if self._direct_host_allowed(direct[1]) else None
        origins = request.headers.get_all("Origin")
        if len(origins) > 1 or (origins and _parse_origin(origins[0]) != effective):
            return None
        return effective

    def _forwarded_origin(self, headers: Headers, host: str) -> Origin | None:
        """The origin behind a trusted TLS proxy, which may name only itself."""
        effective = ("https", host, 443)
        if host not in self._trusted_proxy_hosts:
            return None
        if _single_value(headers, "X-Forwarded-Proto") != "https":
            return None
        if "X-Forwarded-Host" in headers:
            forwarded = _single_value(headers, "X-Forwarded-Host")
            if forwarded is None or _parse_authority(forwarded, "https") != effective:
                return None
        return effective

    def _direct_host_allowed(self, host: str) -> bool:
        bind = self._bind_host
        if host in self._allowed_hosts:
            return True
        if bind is None:
            return False
        bind_address = _ip(bind)
        if bind_address is not None and bind_address.is_unspecified:
            return host == "localhost" or _ip(host) is not None
        if _is_loopback_host(bind):
            return _is_loopback_host(host)
        return host == bind

    def secure_headers(self, status: http.HTTPStatus, headers: Headers) -> None:
        """Add the security headers every response carries, keeping any already set."""
        # websockets closes the transport after any non-upgrade response; say
        # so, or a client sends its next request into a closed connection.
        if status != http.HTTPStatus.SWITCHING_PROTOCOLS:
            if "Connection" in headers:
                del headers["Connection"]
            headers["Connection"] = "close"
        if not self._allow_embedding:
            headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        for name, value in _SECURITY_HEADERS.items():
            headers.setdefault(name, value)
