from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import threading
from collections.abc import Callable
from typing import Any, Optional
from unittest.mock import Mock

import msgspec.msgpack
import pytest

from leika import _messages
from leika._transport import _message_buffer as buffer_impl
from leika._transport._message_buffer import AsyncMessageBuffer, MessageWindow
from leika._transport._websocket import _message_producer

from .serving import run_async


@dataclasses.dataclass
class _Scoped(_messages.Message):
    """A retained message for one scope's subscribers; equal keys coalesce."""

    scope: str
    value: str
    key: Optional[str] = None

    def delivery_scope(self) -> str:
        return self.scope

    def redundancy_key(self) -> str | None:
        return self.key


def _named(name: str) -> _messages.Message:
    """The message a scenario names.

    ``g1``: global. ``a.1``: retained for scope ``a``, and ``a.p=2`` replaces
    any ``a.p=...``. ``rm-1``: a removal; ``rm-b.1`` one in scope ``b``.
    ``begin:a``, ``ready:a``: scope ``a``'s markers.
    """
    if name.startswith(("begin:", "ready:")):
        marker = (
            _messages.PageStreamBeginMessage if name[0] == "b" else _messages.PageStreamReadyMessage
        )
        return marker(name[6:], 1)
    if name.startswith("rm-"):
        page, _, pane = name[3:].rpartition(".")
        return (
            _messages.ViewportPaneRemoveMessage(page, pane)
            if page
            else _messages.GuiRemoveMessage(pane)
        )
    scope, dot, item = name.partition(".")
    if not dot:
        return _messages.PlotlyRuntimeMessage(name)
    return _Scoped(scope, name, f"{scope}.{item.partition('=')[0]}" if "=" in item else None)


class _Client:
    """One client's windows; one not ready within a few loop turns stays pending."""

    def __init__(self, buffer: AsyncMessageBuffer, client_id: int) -> None:
        self.buffer, self.client_id = buffer, client_id
        self.windows = buffer.window_generator(client_id)
        self.pending: asyncio.Future[MessageWindow] | None = None

    async def window(self) -> MessageWindow | None:
        if self.pending is None:
            self.pending = asyncio.ensure_future(self.windows.__anext__())
        for _ in range(20):
            await asyncio.sleep(0)
        if not self.pending.done():
            return None
        window, self.pending = self.pending.result(), None
        return window

    async def receive(self, windows: int | None = None) -> list[list[bytes]]:
        """The messages of each ready window, or of the next ``windows``, each marked sent."""
        received = []
        while windows is None or len(received) < windows:
            window = await self.window()
            if window is None:
                break
            self.buffer.mark_messages_sent(self.client_id, window.last_message_id)
            received.append([record.data for record in window.messages])
        return received


def _buffer(persistent: bool = True, loop: Any = None) -> AsyncMessageBuffer:
    """A buffer whose wakeups a mock loop records, for tests that never window."""
    return AsyncMessageBuffer(loop or Mock(), persistent_messages=persistent)


def _live_buffer(persistent: bool = True, **kwargs: Any) -> AsyncMessageBuffer:
    kwargs.setdefault("window_duration_sec", 0)
    return AsyncMessageBuffer(asyncio.get_running_loop(), persistent_messages=persistent, **kwargs)


def _retained(buffer: AsyncMessageBuffer) -> list[bytes]:
    with buffer._lock:
        return [record.data for record in buffer._queued.values()]


def _wire(*messages: _messages.Message | str) -> list[bytes]:
    return [(_named(m) if isinstance(m, str) else m).encode() for m in messages]


# Steps: ("push", *names), ("register", client), ("scope", client, page),
# ("hold",), ("release",), ("retained", *names), and ("recv", client, *windows),
# which takes exactly those windows, each a space-separated list of names,
# and marks them sent; with no windows it checks that none is ready.
_SCENARIOS = {
    "local buffers drop what they window": (False, 2, [
        ("push", "g1", "g2", "g3"), ("recv", 1, "g1 g2", "g3"), ("retained",),
    ]),
    "persistent buffers replay to every client": (True, 2, [
        ("push", "g1", "g2", "g3"),
        ("recv", 1, "g1 g2", "g3"),
        ("recv", 2, "g1 g2", "g3"),
        ("retained", "g1", "g2", "g3"),
    ]),
    "unsubscribed clients get only global messages": (True, 128, [
        ("push", "g1", "a.1", "g2", "b.1"),
        ("recv", 1, "g1 g2"),
        ("recv", 2, "g1 g2"),
        ("push", "a.2", "g3"),
        ("recv", 1, "g3"),
        ("recv", 1),
        ("recv", 2, "g3"),
    ]),
    "a scope switch frames its replay before live messages": (True, 1, [
        ("push", "a.1", "a.p=1"),
        ("register", 1),
        ("scope", 1, "a"),
        ("recv", 1, "begin:a", "a.1"),
        # A replacement queued mid-replay arrives once, after the ready marker.
        ("push", "a.p=2"),
        ("recv", 1, "ready:a", "a.p=2"),
        ("push", "b.2", "a.2", "g1"),
        ("recv", 1, "a.2", "g1"),
    ]),
    "scope subscriptions isolate clients": (True, 128, [
        ("push", "a.1", "b.1"),
        ("register", 1), ("register", 2), ("scope", 1, "a"), ("scope", 2, "b"),
        ("recv", 1, "begin:a a.1 ready:a"),
        ("recv", 2, "begin:b b.1 ready:b"),
        ("push", "a.2", "b.2", "g1"),
        ("recv", 1, "a.2 g1"),
        ("recv", 2, "b.2 g1"),
    ]),
    "a newer scope request abandons the old replay": (True, 1, [
        ("push", "a.1", "a.2", "b.1"),
        ("register", 1), ("scope", 1, "a"),
        ("recv", 1, "begin:a", "a.1"),
        ("scope", 1, "b"),
        ("recv", 1, "begin:b", "b.1", "ready:b"),
        ("push", "a.3", "b.2"),
        ("recv", 1, "b.2"),
    ]),
    "a held scope request sends earlier global messages first": (True, 128, [
        ("register", 1), ("hold",),
        ("push", "g1", "a.1", "g2"), ("scope", 1, "a"),
        ("recv", 1),
        ("release",),
        ("recv", 1, "g1 g2 begin:a a.1 ready:a"),
    ]),
    "a hold keeps windows until it ends": (False, 128, [
        ("hold",), ("push", "g1"), ("recv", 1), ("retained", "g1"), ("release",), ("recv", 1, "g1"),
    ]),
    "removals are retained until every client was sent past them": (True, 128, [
        ("push", "rm-1", "rm-2"),
        ("retained",),  # No client needs them.
        ("register", 1), ("register", 2), ("push", "rm-3"),
        ("recv", 1, "rm-3"),
        ("retained", "rm-3"),
        ("recv", 2, "rm-3"),
        ("retained",),
    ]),
    "a skipped removal advances the cursor and is collected": (True, 128, [
        ("register", 1), ("push", "g1", "rm-b.1"), ("recv", 1, "g1"), ("retained", "g1"),
        # With nothing to send, the client's caught-up cursor still counts as sent.
        ("push", "rm-b.2"), ("recv", 1), ("retained", "g1"),
    ]),
}  # fmt: skip


@pytest.mark.parametrize(
    ("persistent", "max_window_size", "steps"), _SCENARIOS.values(), ids=_SCENARIOS
)
@run_async
async def test_delivery_scenarios(
    persistent: bool, max_window_size: int, steps: list[tuple[Any, ...]]
) -> None:
    buffer = _live_buffer(persistent, max_window_size=max_window_size)
    clients: dict[int, _Client] = {}
    with contextlib.ExitStack() as hold:
        for step, *args in steps:
            if step == "push":
                assert buffer.push_many([_named(name) for name in args])
            elif step == "register":
                buffer.register_client(args[0])
            elif step == "scope":
                client_id, page = args
                markers = _named(f"begin:{page}"), _named(f"ready:{page}")
                assert buffer.request_delivery_scope(client_id, page, *markers)
            elif step == "hold":
                hold.enter_context(buffer.atomic())
            elif step == "release":
                hold.close()
            elif step == "retained":
                assert _retained(buffer) == _wire(*args)
            else:
                client = clients.setdefault(args[0], _Client(buffer, args[0]))
                expected = [_wire(*window.split()) for window in args[1:]]
                assert await client.receive(len(expected) or 1) == expected


_INVALID = _messages.PlotlyRuntimeMessage(url=1)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("closed_loop", "push", "error"),
    [
        (False, lambda b: b.push(_INVALID), "expected"),
        (False, lambda b: b.push_many([_named("g1"), _INVALID]), "expected"),
        (False, lambda b: b.push(_messages.GuiUpdateMessage("f", {"value": object()})), "value"),
        (True, lambda b: b.push(_named("g1")), "loop is closed"),
        (True, lambda b: b.push_many([_named("g1"), _named("g2")]), "loop is closed"),
    ],
)
def test_failed_push_leaves_the_buffer_unchanged(
    closed_loop: bool, push: Callable[[AsyncMessageBuffer], bool], error: str
) -> None:
    # Validation runs at push; a closed loop raises before any state changes.
    loop = Mock()
    if closed_loop:
        loop.call_soon_threadsafe.side_effect = RuntimeError("loop is closed")
    buffer = _buffer(loop=loop)
    with pytest.raises((TypeError, RuntimeError), match=error):
        push(buffer)
    assert len(buffer) == 0 and loop.call_soon_threadsafe.call_count == int(closed_loop)


def test_closed_buffer_returns_queued_file_capacity_and_refuses_everything() -> None:
    loop = Mock()
    buffer = _buffer(loop=loop)
    buffer.register_client(1)
    assert buffer.reserve_file_bytes(3)
    assert buffer.push(_messages.FileTransferPart("t", 0, b"abc"), file_bytes=3)
    assert buffer.push(_named("rm-1"))
    assert len(buffer) == 2

    # Teardown inside a hold, on a closed loop, neither raises nor schedules.
    loop.call_soon_threadsafe.side_effect = RuntimeError("loop is closed")
    with buffer.atomic():
        buffer.set_done()
    assert (buffer._file_bytes, buffer._file_parts, len(buffer)) == (0, 0, 0)
    assert not buffer.push(_named("g1"))
    assert not buffer.push_many([_named("g1")])
    assert not buffer.request_delivery_scope(1, "a", _named("begin:a"), _named("ready:a"))
    assert not buffer.reserve_file_bytes(1)
    buffer.flush()  # A no-op: the closed loop would raise.
    assert len(buffer) == 0


def test_wakeups_coalesce_and_holds_defer_them() -> None:
    loop = Mock()
    schedule = loop.call_soon_threadsafe
    buffer = _buffer(persistent=False, loop=loop)
    assert buffer.push(_named("g1"))
    assert buffer.push_many([_named("g2")] * 2)
    assert buffer.push_many([])
    for _ in range(1_000):
        buffer.flush()
    assert schedule.call_count == 2
    for callback, *args in (call.args for call in schedule.call_args_list):
        callback(*args)
    assert buffer.message_event.is_set() and buffer.flush_event.is_set()

    # Each pulse is scheduled again only after the previous one ran, and not
    # inside a hold, which also defers synchronous file transfers.
    schedule.reset_mock()
    with buffer.atomic():
        with buffer.atomic():
            assert buffer.push(_named("g3"))
            assert buffer.file_transfer_must_be_deferred()
        assert schedule.call_count == 0
    assert schedule.call_count == 1 and not buffer.file_transfer_must_be_deferred()
    assert buffer.push(_named("g4"))
    buffer.flush()
    buffer.flush()
    assert schedule.call_count == 2


@run_async
async def test_flush_cuts_the_batching_delay_and_closing_ends_windows() -> None:
    buffer = _live_buffer(persistent=False, window_duration_sec=60)
    client = _Client(buffer, 1)
    assert buffer.push(_named("g1"))
    assert await client.receive() == [_wire("g1")]
    assert buffer.push(_named("g2"))
    assert await client.receive() == []
    buffer.flush()
    assert await client.receive() == [_wire("g2")]

    # Closing ends the windows and leaves no flush wait behind.
    buffer.set_done()
    assert client.pending is not None
    with pytest.raises(StopAsyncIteration):
        await client.pending
    assert asyncio.all_tasks() == {asyncio.current_task()}


@run_async
async def test_a_message_waking_an_idle_stream_goes_at_once() -> None:
    buffer = _live_buffer(persistent=False, window_duration_sec=60)
    client = _Client(buffer, 1)
    assert await client.receive() == []
    assert buffer.push(_named("g1"))
    assert await client.receive() == [_wire("g1")]
    # The window just sent holds the next one back for the batching delay.
    assert buffer.push(_named("g2"))
    assert await client.receive() == []
    buffer.set_done()


@run_async
async def test_window_slots_keep_their_pace_through_late_sends_and_flushes() -> None:
    buffer = _live_buffer(persistent=False, window_duration_sec=0.05)
    client = _Client(buffer, 1)
    assert buffer.push(_named("g1"))
    assert await client.receive(1) == [_wire("g1")]
    # A send and receipt that outlast the delay leave none of it to wait.
    assert buffer.push(_named("g2"))
    await asyncio.sleep(0.1)
    assert await client.receive(1) == [_wire("g2")]
    # A slot may be taken a quarter of the delay early.
    await asyncio.sleep(0.04)
    assert buffer.push(_named("g3"))
    assert await client.receive(1) == [_wire("g3")]
    # Flushed windows take no slot, so they push no later window back.
    for name in ("f1", "f2", "f3", "f4"):
        assert buffer.push(_named(name))
        buffer.flush()
        assert await client.receive(1) == [_wire(name)]
    await asyncio.sleep(0.05)
    assert buffer.push(_named("g4"))
    assert await client.receive(1) == [_wire("g4")]
    buffer.set_done()


@run_async
async def test_a_page_request_skips_the_batching_delay() -> None:
    buffer = _live_buffer(window_duration_sec=60)
    client = _Client(buffer, 1)
    assert buffer.push_many([_named("g1"), _named("a.1")])
    assert await client.receive() == [_wire("g1")]
    assert buffer.request_delivery_scope(1, "a", _named("begin:a"), _named("ready:a"))
    assert await client.receive() == [_wire("begin:a", "a.1", "ready:a")]
    buffer.set_done()


@run_async
async def test_messages_are_encoded_once_and_shared_by_every_client() -> None:
    buffer = _live_buffer()
    message = _messages.GuiUpdateMessage("slider", {"value": 1})
    assert buffer.push(message)
    message.updates["value"] = 2
    first, second = await _Client(buffer, 1).window(), await _Client(buffer, 2).window()
    assert first is not None and second is not None
    assert second.messages[0] is first.messages[0]
    # The queued bytes are the message as it was pushed.
    assert msgspec.msgpack.decode(first.messages[0].data)["updates"] == {"value": 1}


def _tab(uuid: str, group: str = "tabs", label: str = "Tab") -> _messages.GuiTabMessage:
    return _messages.GuiTabMessage(uuid, group, _messages.GuiTabProps(label, None))


def _tab_update(label: str) -> _messages.GuiTabUpdateMessage:
    return _messages.GuiTabUpdateMessage("tab", "tabs", _messages.GuiTabProps(label, None))


def _folder(uuid: str, container_uuid: str = "root") -> _messages.Message:
    props = _messages.GuiFolderProps(order=0.0, label=uuid, expand_by_default=True, popup=False)
    return _messages.GuiFolderMessage(uuid=uuid, container_uuid=container_uuid, props=props)


def _update(uuid: str, **updates: object) -> _messages.GuiUpdateMessage:
    return _messages.GuiUpdateMessage(uuid, updates)


def test_coalescing_replaces_only_messages_with_a_shared_redundancy_key() -> None:
    buffer = _buffer()
    label, script, child = _update("field", label="Field"), _named("g1"), _folder("child", "tab")
    snapshot_b = _messages.ViewportPaneSnapshotMessage("beta", ("one",))
    assert buffer.push_many(
        [_update("field", value=1), label, script, script, _tab("tab"), child, _tab_update("Old")]
        + [
            _messages.ServerPongMessage(1.0),
            _messages.ThemeConfigurationMessage("floating", "auto"),
        ]
        + [_messages.GuiFormSubmitMessage("form"), _messages.PageCatalogMessage(("alpha",))]
        + [_messages.ViewportPaneSnapshotMessage("alpha", ("one",)), snapshot_b]
    )
    newest = [
        _tab_update("New"),
        _messages.ServerPongMessage(2.0),
        _messages.ThemeConfigurationMessage("left", "dark"),
        _messages.GuiFormSubmitMessage("form"),
        _messages.PageCatalogMessage(("alpha", "beta")),
        _messages.ViewportPaneSnapshotMessage("alpha", ("two",)),
        _update("field", value=2),
    ]
    assert buffer.push_many(newest)
    # A replacement takes the newest position; a tab's rename never moves its
    # declaration behind the children it contains.
    assert _retained(buffer) == _wire(
        label, script, script, _tab("tab"), child, snapshot_b, *newest
    )


_PANE_PROPS = _messages.ViewportEmptyProps("Pane", True, False)


@pytest.mark.parametrize(
    ("before", "removal", "survivors"),
    [
        pytest.param(
            [_folder("parent"), _folder("child", "parent"), _update("child", value=1)]
            + [_update("grandchild", value=1), _folder("sibling")],
            _messages.GuiRemoveMessage("parent", removed_uuids=("grandchild", "child")),
            [_folder("sibling")],
            id="parent",
        ),
        pytest.param(
            [_tab("tab"), _folder("child", "tab"), _tab_update("Renamed"), _tab("other")],
            _messages.GuiRemoveMessage("tab", removed_uuids=("child",)),
            [_tab("other")],
            id="tab",
        ),
        pytest.param(
            [_tab("outer", "group-a"), _tab("inner", "group-b"), _folder("child", "inner")],
            _messages.GuiRemoveMessage("folder", removed_uuids=("outer", "inner", "child")),
            [],
            id="nested-tabs",
        ),
        pytest.param(
            [_messages.GuiModalMessage(0.0, "modal", "Modal"), _folder("child", "modal")]
            + [_update("child", value=1)],
            _messages.GuiRemoveMessage("modal", removed_uuids=("child",)),
            [],
            id="modal",
        ),
        pytest.param(
            [
                _messages.ViewportPaneMessage("page", "pane", "right", "root", (), _PANE_PROPS),
                _messages.ViewportEmptyMessage("page", "pane", _PANE_PROPS),
                _messages.ViewportPaneUpdateMessage("page", "pane", {"title": "Renamed"}),
                _messages.ViewportPaneUpdateMessage("other", "pane", {"title": "Kept"}),
            ],
            _messages.ViewportPaneRemoveMessage("page", "pane"),
            [_messages.ViewportPaneUpdateMessage("other", "pane", {"title": "Kept"})],
            id="pane",
        ),
    ],
)
def test_removal_purges_entity_state_and_named_descendants(
    before: list[_messages.Message], removal: _messages.Message, survivors: list[_messages.Message]
) -> None:
    buffer = _buffer()
    buffer.register_client(1)
    assert buffer.push_many(before)
    assert buffer.push(removal)
    # The connected client still needs the removal itself.
    assert _retained(buffer) == _wire(*survivors, removal)
    buffer.mark_messages_sent(1, buffer._next_id - 1)
    assert _retained(buffer) == _wire(*survivors)


def test_recreated_entity_replays_without_its_purged_state() -> None:
    buffer = _buffer()
    buffer.register_client(1)
    group = _messages.GuiTabGroupMessage(
        uuid="tabs",
        container_uuid="root",
        props=_messages.GuiTabGroupProps(order=0.0, visible=True),
    )
    removal = _messages.GuiRemoveMessage("tab", removed_uuids=("child",))
    assert buffer.push_many([group, _tab("tab", label="Old"), _folder("child", "tab"), removal])
    assert buffer.push(_tab("tab", label="New"))
    assert _retained(buffer) == _wire(group, _tab("tab", label="New"))


@run_async
async def test_failed_send_keeps_the_removal_until_the_client_unregisters() -> None:
    buffer = _live_buffer()
    buffer.register_client(7)
    assert buffer.push(_named("rm-1"))

    class FailingSocket:
        async def send(self, frame: bytes) -> None:
            assert _retained(buffer) == _wire("rm-1")
            raise RuntimeError("send failed")

    with pytest.raises(RuntimeError, match="send failed"):
        await _message_producer(FailingSocket(), buffer, 7)  # type: ignore[arg-type]
    assert len(buffer) == 0


def test_scope_requests_need_a_connected_client_of_a_persistent_buffer() -> None:
    markers = _named("begin:a"), _named("ready:a")
    buffer = _buffer()
    assert not buffer.request_delivery_scope(1, "a", *markers)
    assert buffer.delivery_scope_from_client(1) is None
    buffer.register_client(1)
    assert buffer.request_delivery_scope(1, "a", *markers)
    assert buffer.request_delivery_scope(1, "b", *markers)
    assert buffer.delivery_scope_from_client(1) == "b"
    buffer.unregister_client(1)
    assert buffer.delivery_scope_from_client(1) is None

    local = _buffer(persistent=False)
    local.register_client(1)
    assert not local.request_delivery_scope(1, "a", *markers)


@pytest.mark.parametrize(
    ("limit", "reserved", "wake", "granted", "held"),
    [
        ("_FILE_TRANSFER_BUFFER_BYTES", [4], lambda b: b.release_file_bytes(4), True, (1, 1)),
        ("_FILE_TRANSFER_BUFFER_PARTS", [1, 1], lambda b: b.release_file_bytes(1), True, (2, 2)),
        ("_FILE_TRANSFER_BUFFER_BYTES", [4], lambda b: b.set_done(), False, (4, 1)),
    ],
    ids=["bytes", "parts", "shutdown"],
)
def test_file_reservation_blocks_at_capacity_until_release_or_shutdown(
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
    reserved: list[int],
    wake: Callable[[AsyncMessageBuffer], None],
    granted: bool,
    held: tuple[int, int],
) -> None:
    monkeypatch.setattr(buffer_impl, limit, sum(reserved))
    buffer = _buffer(persistent=False)
    for size in reserved:
        assert buffer.reserve_file_bytes(size)
    result: list[bool] = []
    thread = threading.Thread(target=lambda: result.append(buffer.reserve_file_bytes(1)))
    thread.start()
    thread.join(timeout=0.05)
    assert thread.is_alive()

    wake(buffer)
    thread.join(timeout=1)
    assert result == [granted]
    assert (buffer._file_bytes, buffer._file_parts) == held


@run_async
async def test_reserved_windows_keep_order_and_own_capacity_until_sent() -> None:
    buffer = _live_buffer(persistent=False)
    parts = [_messages.FileTransferPart("transfer", index, b"ab") for index in range(2)]
    for message, size in ((parts[0], 2), (_named("g1"), 0), (parts[1], 2)):
        assert not size or buffer.reserve_file_bytes(size)
        assert buffer.push(message, file_bytes=size)
    window = await _Client(buffer, 1).window()
    assert window is not None
    assert [record.data for record in window.messages] == _wire(parts[0], "g1", parts[1])
    assert (window.file_bytes, window.file_parts) == (4, 2)
    # Leaving the queue does not free capacity; the completed send does.
    assert len(buffer) == 0 and (buffer._file_bytes, buffer._file_parts) == (4, 2)


@run_async
async def test_windows_stop_before_the_byte_limit_unless_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(buffer_impl, "_WINDOW_MAX_BYTES", 2 * len(_named("g1").encode()))
    buffer = _live_buffer(persistent=False)
    assert buffer.push_many([_named(name) for name in ("g1", "g2", "g3", "g" * 1_000)])
    # A message larger than the limit still goes, alone.
    assert await _Client(buffer, 1).receive() == [
        _wire("g1", "g2"),
        _wire("g3"),
        _wire("g" * 1_000),
    ]


@pytest.mark.parametrize("persistent", [False, True])
@run_async
async def test_sparse_index_compaction_delivers_each_message_once(persistent: bool) -> None:
    buffer = _live_buffer(persistent, max_window_size=16)
    for index in range(128):
        assert buffer.push(_update(str(index), value=0))
    for revision in range(1_000):
        assert buffer.push(_update("0", value=revision))
    # Replaced IDs leave the replay index instead of accumulating.
    assert len(buffer._ids) <= 2 * len(buffer)
    expected = _retained(buffer)
    assert len(expected) == 128
    client = _Client(buffer, 1)
    assert sum(await client.receive(), []) == expected

    assert buffer.push(_update("0", value="live"))
    window = await client.window()
    assert window is not None and window.last_message_id == buffer._next_id - 1
    assert [record.data for record in window.messages] == _wire(_update("0", value="live"))
