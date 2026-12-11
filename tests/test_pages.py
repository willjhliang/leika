from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pytest

import leika
from leika import _messages
from leika._transport._websocket import ClientId

from .serving import wait_for
from .utils import queued_messages


def _retained(server: leika.Server) -> tuple[_messages.Message, ...]:
    return tuple(queued_messages(server._websock_server.get_message_buffer()).values())


def _containers(server: leika.Server) -> dict[str, str]:
    """Each retained GUI component's or command's container, by UUID."""
    return {
        cast(str, getattr(message, "uuid")): cast(str, getattr(message, "container_uuid"))
        for message in _retained(server)
        if hasattr(message, "container_uuid") and hasattr(message, "uuid")
    }


def _client(server: leika.Server, client_id: int) -> tuple[leika.ClientHandle, list[Any]]:
    """A connected client whose own messages are recorded instead of sent."""
    queued: list[Any] = []
    connection = SimpleNamespace(
        client_id=ClientId(client_id),
        register_handler=lambda *_: None,
        queue_message=queued.append,
        queue_message_or_raise=queued.append,
        queue_messages_or_raise=queued.extend,
        get_message_buffer=lambda: SimpleNamespace(event_loop=server._event_loop),
    )
    client = leika.ClientHandle(connection, server)  # type: ignore[arg-type]
    with server._client_lock:
        server._connected_clients[client.client_id] = client
    return client, queued


def test_default_page_keeps_the_one_page_api_bootstrap_order_and_label(
    server: leika.Server,
) -> None:
    assert tuple(server.pages) == (server.pages.default,)
    assert server.panes is server.pages.default.panes
    messages = _retained(server)
    kinds = [type(message) for message in messages]
    first = (
        _messages.WorkspaceConfigurationMessage,
        _messages.PageCreateMessage,
        _messages.ViewportPaneSnapshotMessage,
    )
    order = [kinds.index(kind) for kind in first]
    assert order == sorted(order)
    assert messages[order[1]] == _messages.PageCreateMessage("default", "Main", is_default=True)
    assert messages[order[2]] == _messages.ViewportPaneSnapshotMessage("default", pane_ids=())

    for label, expected in (("", "Main"), ("Overview", "Overview")):
        with leika.Server(host="127.0.0.1", port=0, label=label, verbose=False) as labelled:
            assert labelled.pages.default.name == expected
    # Renaming keeps the page's ID.
    page = server.pages.default
    page.name = "Renamed"
    assert (page.name, page.page_id) == ("Renamed", "default")
    updates = [m for m in _retained(server) if isinstance(m, _messages.PageUpdateMessage)]
    assert updates[-1] == _messages.PageUpdateMessage("default", "Renamed")


def test_pages_scope_pane_ids_placement_updates_and_removal(server: leika.Server) -> None:
    frame = np.zeros((2, 3, 3), dtype=np.uint8)
    diagnostics = server.pages.add("Diagnostics", page_id="diagnostics")
    main_pane = server.panes.add_image(frame, pane_id="shared", title="Main")
    diagnostics_pane = diagnostics.panes.add_image(frame, pane_id="shared", title="Diagnostics")
    with pytest.raises(ValueError, match="Unknown or hidden relative"):
        diagnostics.panes.add_row(relative_to="main-only")
    server.panes.add_image(frame, pane_id="main-only")
    with pytest.raises(ValueError, match="Unknown or hidden relative"):
        diagnostics.panes.add_column(relative_to="main-only")

    main_pane.title = "Renamed main"
    diagnostics_pane.title = "Renamed diagnostics"
    assert (main_pane.title, diagnostics_pane.title) == ("Renamed main", "Renamed diagnostics")

    def shared_content() -> list[Any]:
        return [
            m
            for m in _retained(server)
            if isinstance(m, _messages.ViewportImageMessage) and m.pane_id == "shared"
        ]

    creates = shared_content()
    assert {message.page_id for message in creates} == {"default", "diagnostics"}
    assert creates[0].redundancy_key() != creates[1].redundancy_key()
    main_pane.remove()
    assert diagnostics.panes._handle_from_pane_id["shared"] is diagnostics_pane
    assert diagnostics_pane.title == "Renamed diagnostics"
    assert [message.page_id for message in shared_content()] == ["diagnostics"]


@pytest.mark.parametrize(
    ("name", "page_id", "error", "match"),
    [
        ("", "empty-name", ValueError, "must not be empty"),
        (1, "bad-name", TypeError, "page name must be a string"),
        ("Bad id", "", ValueError, "must not be empty"),
        ("Bad id", True, TypeError, "Page ID must be a string"),
        ("Bad id", "constructor", ValueError, "reserved browser"),
        ("Bad id", "bad\ud800", ValueError, "surrogate"),
        ("Bad id", "😀" * 512 + "x", ValueError, "1024 UTF-16"),
        ("Main", "taken-name", ValueError, "Page name 'Main' already exists"),
    ],
)
def test_page_validation_is_transactional(
    server: leika.Server, name: Any, page_id: Any, error: type[Exception], match: str
) -> None:
    before = (tuple(server.pages), _retained(server))
    with pytest.raises(error, match=match):
        server.pages.add(name, page_id=page_id)
    assert (tuple(server.pages), _retained(server)) == before
    # Exactly at the limit is fine.
    assert server.pages.add("Limit", page_id="😀" * 512).page_id == "😀" * 512


def test_failed_page_changes_leave_no_trace(
    server: leika.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis = server.pages.add("Analysis", page_id="analysis")
    handlers = server._websock_server._incoming_handlers[_messages.GuiUpdateMessage]
    before = (_retained(server), len(handlers))
    with pytest.raises(ValueError, match="Page name 'Main' already exists"):
        analysis.name = "Main"

    def fail(_: object) -> None:
        raise RuntimeError("page batch failed")

    monkeypatch.setattr(server._websock_server, "queue_messages_or_raise", fail)
    with pytest.raises(RuntimeError, match="page batch failed"):
        server.pages.add("Rejected", page_id="rejected")
    assert [page.name for page in server.pages] == ["Main", "Analysis"]
    assert "rejected" not in server.pages._page_from_page_id
    # Nor does a GUI for the rejected page listen to browsers.
    assert (_retained(server), len(handlers)) == before


def test_each_page_has_its_own_gui_and_server_gui_is_the_default_pages(
    server: leika.Server,
) -> None:
    analysis = server.pages.add("Analysis", page_id="analysis")
    assert server.gui is server.pages.default.gui
    assert isinstance(analysis.gui, leika.GuiApi)
    assert analysis.gui is analysis.gui and analysis.gui is not server.gui

    gain = server.gui.add_slider("Gain", min=0.0, max=1.0, step=0.1, initial_value=0.5)
    save = server.gui.add_command("Save")
    with analysis.gui.add_folder("Fit") as fit:
        rate = analysis.gui.add_number("Rate", initial_value=0.1)
        # A container directs only its own page's GUI.
        elsewhere = server.gui.add_checkbox("Elsewhere", initial_value=False)
    refit = analysis.gui.add_command("Refit")

    containers = _containers(server)
    # Each page's top-level controls and commands name that page's root,
    # derived from its stable ID; the browser shows the selected page's.
    assert containers[gain.id] == containers[save.id] == containers[elsewhere.id] == "page:default"
    assert containers[fit.id] == containers[refit.id] == "page:analysis"
    assert containers[rate.id] == fit.id
    # Renaming a page keeps its controls.
    analysis.name = "Results"
    rate.value = 0.2
    assert not rate._impl.removed and _containers(server)[fit.id] == "page:analysis"


def test_a_page_gui_resets_and_retires_only_its_own_controls(server: leika.Server) -> None:
    analysis = server.pages.add("Analysis", page_id="analysis")
    gain = server.gui.add_checkbox("Gain", initial_value=True)
    rate = analysis.gui.add_number("Rate", initial_value=0.1)
    refit = analysis.gui.add_command("Refit")
    analysis.gui.reset()
    assert rate._impl.removed and refit._impl.removed and not gain._impl.removed
    # Later browsers receive none of the reset page's controls.
    assert _containers(server).keys() == {gain.id}

    # Stopping the server retires every page's GUI.
    analysis.gui.add_number("Rate", initial_value=0.1)
    server.stop()
    for page in server.pages:
        with pytest.raises(RuntimeError, match="no longer active"):
            page.gui.add_checkbox("Late", initial_value=False)


def test_browser_input_reaches_a_control_on_another_page(server: leika.Server) -> None:
    analysis = server.pages.add("Analysis", page_id="analysis")
    rate = analysis.gui.add_number("Rate", initial_value=0.1)
    refit = analysis.gui.add_command("Refit")
    seen: list[object] = []
    rate.on_update(lambda event: seen.append(event.value))
    refit.on_trigger(lambda event: seen.append(event.target.label))
    client, _ = _client(server, 3)

    incoming = server._websock_server._handle_incoming_message
    asyncio.run(incoming(ClientId(3), _messages.GuiUpdateMessage(rate.id, {"value": 0.5})))
    asyncio.run(incoming(ClientId(3), _messages.CommandTriggerMessage(refit.id)))
    wait_for(lambda: len(seen) >= 2)
    assert seen == [0.5, "Refit"] and rate.value == 0.5
    assert client.gui._resolve_client(ClientId(3)) is client


def test_a_client_gui_adds_to_its_view_of_the_default_page(server: leika.Server) -> None:
    server.pages.add("Analysis", page_id="analysis")
    client, queued = _client(server, 5)
    mine = client.gui.add_checkbox("Mine", initial_value=True)
    shortcut = client.gui.add_command("Shortcut")
    containers = {message.uuid: message.container_uuid for message in queued}
    assert containers == {mine.id: "page:default", shortcut.id: "page:default"}
    # Nothing of it reaches other browsers.
    assert mine.id not in _containers(server)
