"""The server's part of latency measurement: echo a client's ping to it alone, now."""

from __future__ import annotations

from types import SimpleNamespace

import leika
from leika import _messages
from leika._transport._websocket import ClientId


def _client(server: leika.Server, client_id: int) -> SimpleNamespace:
    """A connected client recording what it is sent and how often it is flushed."""
    client = SimpleNamespace(
        messages=[], flushes=[], gui=SimpleNamespace(_retire_scope=lambda: None)
    )
    client._websock_connection = SimpleNamespace(queue_message=client.messages.append)
    client.flush = lambda: client.flushes.append(True)
    server._connected_clients[client_id] = client  # type: ignore[assignment]
    return client


def test_a_ping_is_echoed_immediately_to_its_sender_alone(server: leika.Server) -> None:
    pinger, bystander = _client(server, 1), _client(server, 2)
    server._handle_client_ping(ClientId(1), _messages.ClientPingMessage(sent_ms=1234.5))

    # The stamp is the client's own clock, echoed rather than read.
    assert pinger.messages == [_messages.ServerPongMessage(sent_ms=1234.5)]
    # Waiting out the outgoing window would read as latency.
    assert len(pinger.flushes) == 1
    assert bystander.messages == []


def test_unanswerable_pings_are_dropped(server: leika.Server) -> None:
    client = _client(server, 1)
    for stamp in (float("nan"), float("inf"), float("-inf")):
        server._handle_client_ping(ClientId(1), _messages.ClientPingMessage(sent_ms=stamp))
    # A client that disconnected after pinging has nobody left to answer.
    server._handle_client_ping(ClientId(99), _messages.ClientPingMessage(sent_ms=1.0))
    assert (client.messages, client.flushes) == ([], [])


def test_only_the_latest_pending_pong_is_kept() -> None:
    # Pings never replace one another; pongs coalesce in the outgoing buffer.
    assert _messages.ClientPingMessage(sent_ms=1.0).redundancy_key() is None
    pongs = (_messages.ServerPongMessage(sent_ms=1.0), _messages.ServerPongMessage(sent_ms=2.0))
    assert pongs[0].redundancy_key() == pongs[1].redundancy_key()
