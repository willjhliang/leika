from __future__ import annotations

import builtins
import contextlib
import contextvars
import dataclasses
import math
import threading
import time
from asyncio import AbstractEventLoop
from collections import deque
from collections.abc import Coroutine, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Iterable,
    Sequence,
    TypeVar,
    cast,
    overload,
)

import numpy as np
from typing_extensions import Literal, LiteralString, assert_never

from . import _messages
from ._async_errors import print_async_errors, print_async_exception
from ._file_transfer import PREVIEW_MAX_BYTES, validate_file_display_name
from ._gui_handles import (
    CommandEvent,
    CommandHandle,
    FileContent,
    GuiButtonGroupHandle,
    GuiButtonHandle,
    GuiCheckboxHandle,
    GuiColorHandle,
    GuiDividerHandle,
    GuiDownloadButtonHandle,
    GuiDropdownHandle,
    GuiEvent,
    GuiFolderHandle,
    GuiFormHandle,
    GuiHtmlHandle,
    GuiImageHandle,
    GuiInputHandle,
    GuiListHandle,
    GuiModalHandle,
    GuiMultiSliderHandle,
    GuiNumberHandle,
    GuiPlaybackHandle,
    GuiPlotlyHandle,
    GuiPreviewButtonHandle,
    GuiProgressBarHandle,
    GuiSliderHandle,
    GuiTabGroupHandle,
    GuiTextHandle,
    GuiToggleGroupHandle,
    GuiUploadButtonHandle,
    GuiVectorHandle,
    GuiVideoControlsHandle,
    PlaybackEvent,
    UploadedFile,
    VideoTimelineEvent,
    _file_content,
    _GuiFileButtonHandle,
    _GuiHandle,
    _GuiHandleState,
    _make_uuid,
)
from ._icons import svg_from_icon
from ._icons_enum import IconName
from ._image_encoding import _validate_image_encoding_options, prepare_image
from ._messages import ButtonColor, FileTransferPartAck
from ._notification_handle import NotificationHandle
from ._plotly import plotly_config, plotly_json, plotly_theme_templates
from ._validation import validate_finite_number as _validate_number
from ._validation import validate_nonnegative_integer as _validate_nonnegative_integer

if TYPE_CHECKING:
    import plotly.graph_objects as go

    from ._client_handle import ClientHandle
    from ._server import Server
    from ._transport._websocket import ClientId

IntOrFloat = TypeVar("IntOrFloat", int, float)
TString = TypeVar("TString", bound=str)
TLiteralString = TypeVar("TLiteralString", bound=LiteralString)
THandle = TypeVar("THandle", bound=_GuiHandle)

_PreviewWorkKind = Literal["warm", "preview", "reload", "watch"]

_FILE_UPLOAD_MAX_BYTES = 64 * 1024 * 1024
"""Largest file a browser may upload."""

_FILE_UPLOAD_PART_BYTES = 512 * 1024
"""Exact upload part size, except for the final part."""

_PROTOCOL_IDENTIFIER_MAX_CHARS = 128
_MIME_TYPE_MAX_CHARS = 255
_PREVIEW_PENDING_PER_SOURCE_MAX = 32


def _valid_protocol_identifier(value: object) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= _PROTOCOL_IDENTIFIER_MAX_CHARS
        and all(32 <= ord(character) < 127 for character in value)
    )


def _valid_mime_type(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= _MIME_TYPE_MAX_CHARS
        and all(ord(character) >= 32 and ord(character) != 127 for character in value)
    )


@dataclasses.dataclass(frozen=True)
class _PreviewWorkItem:
    """One preview operation, already scoped to its originating browser."""

    kind: _PreviewWorkKind
    client_id: ClientId
    client: ClientHandle
    handle: GuiPreviewButtonHandle
    run: Callable[[], None]


@dataclasses.dataclass
class _PreviewWorkState:
    """FIFO owned by one ``(client_id, source_uuid)`` pair."""

    pending: deque[_PreviewWorkItem] = dataclasses.field(default_factory=deque)
    active_kind: _PreviewWorkKind | None = None
    worker: Future[Any] | None = None


@dataclasses.dataclass
class _Upload:
    """One browser upload in progress."""

    handle: GuiUploadButtonHandle
    filename: str
    size: int
    content: bytearray = dataclasses.field(default_factory=bytearray)


def _compute_step(x: float | None) -> float:
    """The increment of a number's last decimal digit: 12 -> 1, 12.02 -> 0.01."""
    return 1.0 if x is None else 10.0 ** (-_compute_precision_digits(x))


def _compute_precision_digits(x: float) -> int:
    """Decimal digits a number uses, up to 7: 12 -> 0, 0.007 -> 3."""
    digits = 0
    while x != round(x, ndigits=digits) and digits < 7:
        digits += 1
    return digits


class GuiApi:
    """Adds controls to a control panel.

    Each page has one, :attr:`Page.gui`, whose controls every client sees on
    that page; :attr:`Server.gui` is the default page's. Each client's
    :attr:`ClientHandle.gui` adds controls to that client's view of the default
    page only. Containers place the elements created inside their ``with``
    block into themselves.
    """

    _container_stack: contextvars.ContextVar[tuple[str, ...]]
    """Containers the current context is inside, innermost last. A ContextVar
    isolates threads and interleaved asyncio tasks."""

    def __init__(
        self,
        owner: Server | ClientHandle,
        thread_executor: ThreadPoolExecutor,
        event_loop: AbstractEventLoop,
        *,
        page_id: str,
    ) -> None:
        from ._server import Server

        self._owner = owner
        # The browser derives the same root, which also scopes commands, from
        # its selected page.
        self._root = f"page:{page_id}"
        self._lock = threading.RLock()
        """Linearizes registries, handle state, lifecycle, and wire order."""
        self._container_stack = contextvars.ContextVar(
            f"leika_gui_container_stack_{id(self)}",
            default=(),
        )
        self._thread_executor = thread_executor
        self._event_loop = event_loop
        server = owner if isinstance(owner, Server) else owner._server
        self._server = server
        self._next_order = server._next_gui_order

        self._websock_interface = (
            owner._websock_server if isinstance(owner, Server) else owner._websock_connection
        )

        self._terminal = False
        self._handles: dict[str, _GuiHandle[Any]] = {}
        """Every live handle in this scope, by UUID."""
        self._root_children: dict[str, _GuiHandle[Any]] = {}
        self._uploads: dict[tuple[ClientId, str], _Upload] = {}
        self._preview_work_from_key: dict[tuple[ClientId, str], _PreviewWorkState] = {}
        self._preview_work_lock = threading.RLock()
        self._callback_queue: deque[tuple[tuple[Callable[[Any], object], ...], object]] = deque()
        self._callback_draining = False

        register = self._websock_interface.register_handler
        register(_messages.GuiUpdateMessage, self._handle_gui_updates)
        register(_messages.GuiPlaybackCommandMessage, self._handle_playback_command)
        register(_messages.GuiVideoTimelineMessage, self._handle_video_timeline)
        register(_messages.GuiRefreshMessage, self._handle_gui_refresh)
        register(_messages.GuiDropdownOpenMessage, self._handle_gui_dropdown_open)
        register(_messages.GuiButtonHoldMessage, self._handle_gui_button_hold)
        register(_messages.GuiPreviewOpenMessage, self._handle_gui_preview_open)
        register(_messages.GuiPreviewWarmMessage, self._handle_gui_preview_warm)
        register(_messages.GuiPreviewReloadMessage, self._handle_gui_preview_reload)
        register(_messages.GuiPreviewWatchMessage, self._handle_gui_preview_watch)
        register(_messages.GuiFormSubmitMessage, self._handle_gui_form_submit)
        register(_messages.GuiFormResetMessage, self._handle_gui_form_reset)
        register(_messages.FileTransferStartUpload, self._handle_file_transfer_start)
        register(_messages.FileTransferPart, self._handle_file_transfer_part)
        register(_messages.FileTransferAbort, self._handle_file_transfer_abort)
        register(_messages.CommandTriggerMessage, self._handle_command_trigger)
        register(_messages.GuiCloseModalMessage, self._handle_gui_close_modal)

    def _check_active_locked(self) -> None:
        if self._terminal:
            raise RuntimeError(
                "This GUI is no longer active: its client disconnected or the server stopped."
            )

    def _add(
        self,
        handle_type: type[THandle],
        props: Any,
        value: Any = None,
        *,
        parent: str | None,
        icon: IconName | None = None,
        attributes: Mapping[str, Any] | None = None,
    ) -> THandle:
        """Validate, register and publish a new handle inside ``parent``.

        ``attributes`` are the handle's private state, set before validation.
        """
        if icon is not None:
            props = dataclasses.replace(props, _icon_html=svg_from_icon(icon))
        with self._lock:
            self._check_active_locked()
            handle = handle_type(_GuiHandleState(_make_uuid(), self, props, value, parent, icon))
            for name, attribute in (attributes or {}).items():
                object.__setattr__(handle, name, attribute)
            impl = handle._impl
            impl.props, impl.value = handle._validate(props, value)
            if isinstance(handle, GuiInputHandle) and handle._is_field():
                impl.initial_value = impl.value
            impl.update_timestamp = time.time()
            siblings = None if parent is None else self._children(parent)
            container = self._handles.get(parent) if parent is not None else None
            if isinstance(container, GuiFormHandle):
                container._admit(handle)
            self._websock_interface.queue_message_or_raise(handle._create_message())
            self._handles[impl.uuid] = handle
            if siblings is not None:
                siblings[impl.uuid] = handle
        return handle

    def _add_control(
        self,
        handle_type: type[THandle],
        value: Any = None,
        /,
        *,
        order: float | None,
        icon: IconName | None = None,
        attributes: Mapping[str, Any] | None = None,
        **props: Any,
    ) -> THandle:
        """Add a panel control to the current container, built from its props
        dataclass (the handle's base) and its order."""
        props_type = next(
            base for base in handle_type.__mro__ if "__dataclass_fields__" in vars(base)
        )
        return self._add(
            handle_type,
            props_type(order=self._apply_default_order(order), **props),
            value,
            parent=self._get_container_uuid(),
            icon=icon,
            attributes=attributes,
        )

    def _children(self, container_uuid: str) -> dict[str, _GuiHandle[Any]]:
        if container_uuid == self._root:
            return self._root_children
        container = self._handles.get(container_uuid)
        if container is None:
            raise RuntimeError("GUI parent container has been removed.")
        return container._impl.children

    def _unregister(self, handle: _GuiHandle[Any]) -> None:
        """Forget a retired handle and the work it owns."""
        impl = handle._impl
        self._handles.pop(impl.uuid, None)
        parent = impl.parent_container_id
        if parent == self._root:
            self._root_children.pop(impl.uuid, None)
        elif parent in self._handles:
            self._handles[parent]._impl.children.pop(impl.uuid, None)
        if isinstance(handle, GuiUploadButtonHandle):
            self._discard_file_uploads(source_component_uuid=impl.uuid)
        if isinstance(handle, GuiPreviewButtonHandle):
            self._discard_preview_work(source_component_uuid=impl.uuid)

    def _ancestor_form(self, container_uuid: str | None) -> GuiFormHandle | None:
        """The form enclosing a container, through folders, tab groups and tabs."""
        while container_uuid is not None and container_uuid != self._root:
            container = self._handles.get(container_uuid)
            if container is None:
                return None
            if isinstance(container, GuiFormHandle):
                return container
            container_uuid = container._impl.parent_container_id
        return None

    def _schedule_callbacks(
        self,
        callbacks: tuple[Callable[[Any], object], ...],
        event: object,
    ) -> None:
        """Run callbacks for a committed programmatic change, in submission order."""
        if not callbacks:
            return
        with self._lock:
            self._callback_queue.append((callbacks, event))
            if self._callback_draining:
                return
            self._callback_draining = True

        def start() -> None:
            self._event_loop.create_task(self._drain_callbacks()).add_done_callback(
                print_async_errors
            )

        try:
            self._event_loop.call_soon_threadsafe(start)
        except Exception as error:
            # State and wire publication already committed; report the loss.
            with self._lock:
                self._callback_queue.clear()
                self._callback_draining = False
            print_async_exception(error)

    async def _drain_callbacks(self) -> None:
        try:
            while True:
                with self._lock:
                    if not self._callback_queue:
                        return
                    callbacks, event = self._callback_queue.popleft()
                await self._run_callbacks(callbacks, event)
        finally:
            with self._lock:
                self._callback_draining = False

    async def _run_callbacks(self, callbacks: Iterable[Callable[..., Any]], event: object) -> None:
        """Run a callback snapshot in order, outside the lock; failures are reported."""
        for callback in callbacks:
            await self._server._await_user_callback(callback, event)

    def _apply_default_order(self, order: float | None) -> float:
        """Return a finite explicit order, or the next owner order."""
        if order is None:
            return self._next_order()
        return float(_validate_number(order, "order"))

    def _resolve_client(self, client_id: ClientId) -> ClientHandle | None:
        """The client that sent a message, or None if it has disconnected since."""
        from ._client_handle import ClientHandle
        from ._server import Server

        with self._server._client_lock:
            connected = self._server._connected_clients.get(client_id)
            if isinstance(self._owner, ClientHandle):
                # A client GUI accepts only its own live connection, which an
                # already-queued handler can outlive.
                return self._owner if connected is self._owner else None
            if isinstance(self._owner, Server):
                return connected
        assert_never(self._owner)

    async def _handle_gui_dropdown_open(
        self, client_id: ClientId, message: _messages.GuiDropdownOpenMessage
    ) -> None:
        client = self._resolve_client(client_id)
        if client is None:
            return
        with self._lock:
            handle = self._handles.get(message.uuid)
            if not isinstance(handle, GuiDropdownHandle) or not handle._accepts_input():
                return
            event = GuiEvent(client, client_id, handle, handle.value)
            callbacks = tuple(handle._open_callbacks)
        await self._run_callbacks(callbacks, event)

    async def _handle_gui_refresh(
        self, client_id: ClientId, message: _messages.GuiRefreshMessage
    ) -> None:
        if not 1 <= len(message.request_id) <= 128:
            return
        with self._lock:
            if not isinstance(self._handles.get(message.uuid), GuiInputHandle):
                return
        try:
            await self._handle_gui_updates(
                client_id, _messages.GuiUpdateMessage(message.uuid, message.updates)
            )
        finally:
            # A no-op or rejected value must also settle the panes' refresh.
            for page in self._server.pages:
                page.panes._ack_refresh(message.uuid, message.request_id, client_id)

    async def _handle_gui_updates(
        self,
        client_id: ClientId,
        message: _messages.GuiUpdateMessage,
        *,
        preview_request: _messages.GuiPreviewOpenMessage | None = None,
    ) -> None:
        """Apply one browser value, echo it to the other browsers, then run callbacks."""
        client = self._resolve_client(client_id)
        if client is None or message.updates.keys() != {"value"}:
            return
        with self._lock:
            handle = self._handles.get(message.uuid)
            if not isinstance(handle, GuiInputHandle) or not handle._accepts_input():
                return
            try:
                change = handle._prepare({"value": handle._client_value(message.updates["value"])})
            except (TypeError, ValueError, OverflowError):
                return
            file_button = isinstance(handle, _GuiFileButtonHandle)
            if change is None or (file_button and handle._impl.props._busy):
                return
            # The source browser already shows its own edit.
            handle._commit(change, exclude_client=client_id)
            if file_button:
                # Busy until the file is out, so one press sends one file.
                handle._update({"_busy": True})
            event = GuiEvent(client, client_id, handle, change.value)
            callbacks = tuple(handle._impl.callbacks)

        if isinstance(handle, GuiDownloadButtonHandle):
            # The file is on its way before whatever else the press does.
            callbacks = (handle._send, *callbacks)
        if isinstance(handle, GuiPreviewButtonHandle):
            preview = handle
            try:
                accepted = self._queue_preview_work(
                    "preview",
                    client_id,
                    client,
                    preview,
                    lambda: preview._send(event, preview_request),
                )
            except BaseException:
                preview._finish_press()
                raise
            if not accepted:
                preview._finish_press()
        # User code never runs under the registry/state lock.
        await self._run_callbacks(callbacks, event)

    async def _handle_playback_command(
        self, client_id: ClientId, message: _messages.GuiPlaybackCommandMessage
    ) -> None:
        client = self._resolve_client(client_id)
        if client is None:
            return
        with self._lock:
            handle = self._handles.get(message.uuid)
            if (
                not isinstance(handle, GuiPlaybackHandle)
                or handle._impl.removed
                or handle.disabled
                or not handle.visible
                or handle.duration == 0
            ):
                return
            try:
                handle._command(message.action, message.value)
            except (TypeError, ValueError, OverflowError):
                return
            event = PlaybackEvent(
                client,
                client_id,
                handle,
                message.action,
                message.value if message.action in ("seek", "step", "speed") else None,
                handle.state,
            )
            callbacks = tuple(handle._impl.callbacks)
        await self._run_callbacks(callbacks, event)

    async def _handle_video_timeline(
        self, client_id: ClientId, message: _messages.GuiVideoTimelineMessage
    ) -> None:
        client = self._resolve_client(client_id)
        numbers = (message.time, message.duration, message.rate)
        if (
            client is None
            or not all(math.isfinite(number) for number in numbers)
            or message.time < 0
            or message.duration < 0
            or message.rate <= 0
        ):
            return
        with self._lock:
            handle = self._handles.get(message.uuid)
            if not isinstance(handle, GuiVideoControlsHandle) or not handle._impl.callbacks:
                return
            event = VideoTimelineEvent(
                client,
                client_id,
                handle,
                message.time,
                message.duration,
                message.playing,
                message.rate,
                message.loop,
                message.changed,
            )
            callbacks = tuple(handle._impl.callbacks)
        await self._run_callbacks(callbacks, event)

    async def _handle_gui_button_hold(
        self, client_id: ClientId, message: _messages.GuiButtonHoldMessage
    ) -> None:
        client = self._resolve_client(client_id)
        if client is None:
            return
        with self._lock:
            handle = self._handles.get(message.uuid)
            if not isinstance(handle, GuiButtonHandle) or not handle._accepts_input():
                return
            callbacks = tuple(handle._hold_callbacks.get(message.frequency, ()))
            event = GuiEvent(client, client_id, handle, handle._impl.value)
        await self._run_callbacks(callbacks, event)

    def _preview_button_for(
        self, uuid: str, client_id: ClientId
    ) -> tuple[GuiPreviewButtonHandle, ClientHandle] | None:
        """The preview button a message names and the client that sent it, or
        None for any mismatch, which the browser does not wait on."""
        client = self._resolve_client(client_id)
        if client is None:
            return None
        with self._lock:
            handle = self._handles.get(uuid)
            if not isinstance(handle, GuiPreviewButtonHandle) or not handle._accepts_input():
                return None
            return handle, client

    def _queue_preview_work(
        self,
        kind: _PreviewWorkKind,
        client_id: ClientId,
        client: ClientHandle,
        handle: GuiPreviewButtonHandle,
        run: Callable[[], None],
    ) -> bool:
        """Queue preview work, returning whether it was admitted.

        One worker drains one FIFO per ``(client, source)``, so a slow warm or
        reload cannot finish after a newer press and replace newer contents.
        Warm and watch are advisory: dropped while other work is pending, and
        superseded by a press or reload. Presses and reloads always run.
        """
        item = _PreviewWorkItem(kind, client_id, client, handle, run)
        key = (client_id, handle._impl.uuid)

        with self._preview_work_lock:
            state = self._preview_work_from_key.setdefault(key, _PreviewWorkState())
            has_work = state.active_kind is not None or bool(state.pending)
            if kind in ("warm", "watch") and has_work:
                return False
            if kind in ("preview", "reload"):
                state.pending = deque(
                    queued for queued in state.pending if queued.kind not in ("warm", "watch")
                )
            if len(state.pending) >= _PREVIEW_PENDING_PER_SOURCE_MAX:
                return False
            state.pending.append(item)
            if state.worker is not None:
                return True
            try:
                state.worker = self._thread_executor.submit(self._run_preview_work, key, state)
            except BaseException:
                self._preview_work_from_key.pop(key, None)
                raise
            state.worker.add_done_callback(print_async_errors)
            return True

    def _run_preview_work(self, key: tuple[ClientId, str], state: _PreviewWorkState) -> None:
        """Drain one preview FIFO, on exactly one pool worker."""
        while True:
            with self._preview_work_lock:
                if self._preview_work_from_key.get(key) is not state:
                    return
                if not state.pending:
                    self._preview_work_from_key.pop(key, None)
                    return
                item = state.pending.popleft()
                state.active_kind = item.kind

            try:
                # An item can go stale while an earlier one runs.
                if (
                    not item.handle._impl.removed
                    and self._resolve_client(item.client_id) is item.client
                ):
                    item.run()
            except BaseException as error:
                print_async_exception(error)
                if item.kind == "preview":
                    # Close the loading dialog the click opened.
                    with contextlib.suppress(Exception):
                        item.client._websock_connection.queue_message(
                            _messages.GuiPreviewCancelMessage(item.handle._impl.uuid)
                        )
                        item.client.gui.add_notification(
                            "Could not preview file",
                            "The file could not be prepared. Try again after checking its source.",
                        )
            finally:
                if item.kind == "preview":
                    item.handle._finish_press()
                with self._preview_work_lock:
                    if self._preview_work_from_key.get(key) is state:
                        state.active_kind = None

    def _discard_preview_work(
        self,
        *,
        client_id: ClientId | None = None,
        source_component_uuid: str | None = None,
    ) -> None:
        """Drop queued preview work for a disconnected client or removed source."""
        workers: list[Future[Any]] = []
        discarded_presses: list[GuiPreviewButtonHandle] = []
        with self._preview_work_lock:
            stale = [
                key
                for key in self._preview_work_from_key
                if (client_id is None or key[0] == client_id)
                and (source_component_uuid is None or key[1] == source_component_uuid)
            ]
            for key in stale:
                state = self._preview_work_from_key.pop(key)
                discarded_presses.extend(
                    item.handle for item in state.pending if item.kind == "preview"
                )
                state.pending.clear()
                if state.worker is not None:
                    workers.append(state.worker)

        # A running worker stops before its next item, its state being gone.
        for worker in workers:
            worker.cancel()
        # Release discarded presses outside the preview lock: it takes the GUI lock.
        for handle in discarded_presses:
            handle._finish_press()

    async def _handle_gui_preview_open(
        self, client_id: ClientId, message: _messages.GuiPreviewOpenMessage
    ) -> None:
        if self._preview_button_for(message.uuid, client_id) is None:
            return
        # A press, with its busy state, ordering and on_click callbacks.
        await self._handle_gui_updates(
            client_id,
            _messages.GuiUpdateMessage(message.uuid, {"value": True}),
            preview_request=message,
        )

    async def _handle_gui_preview_warm(
        self, client_id: ClientId, message: _messages.GuiPreviewWarmMessage
    ) -> None:
        """A preview button scrolled into view: send its file ahead of a press."""
        found = self._preview_button_for(message.uuid, client_id)
        if found is None:
            return
        handle, client = found
        self._queue_preview_work("warm", client_id, client, handle, lambda: handle._warm(client))

    async def _handle_gui_preview_reload(
        self, client_id: ClientId, message: _messages.GuiPreviewReloadMessage
    ) -> None:
        """A reader asked an open preview for the file again."""
        found = self._preview_button_for(message.uuid, client_id)
        if found is None:
            return
        handle, client = found
        event = GuiEvent(client, client_id, handle, handle._impl.value)
        self._queue_preview_work("reload", client_id, client, handle, lambda: handle._reload(event))

    async def _handle_gui_preview_watch(
        self, client_id: ClientId, message: _messages.GuiPreviewWatchMessage
    ) -> None:
        """An open preview asks whether its file has changed."""
        found = self._preview_button_for(message.uuid, client_id)
        if found is None:
            return
        handle, client = found
        version = message.version
        self._queue_preview_work(
            "watch", client_id, client, handle, lambda: handle._watch(client, version)
        )

    def _form_for(
        self, client_id: ClientId, uuid: str
    ) -> tuple[GuiFormHandle, ClientHandle] | None:
        client = self._resolve_client(client_id)
        with self._lock:
            form = self._handles.get(uuid)
            if client is None or not isinstance(form, GuiFormHandle) or form._impl.removed:
                return None
            return form, client

    async def _handle_gui_form_submit(
        self, client_id: ClientId, message: _messages.GuiFormSubmitMessage
    ) -> None:
        """Publish a browser form submit, then run the form's callbacks."""
        found = self._form_for(client_id, message.uuid)
        if found is None:
            return
        form, client = found
        await self._run_callbacks(form._submit(), GuiEvent(client, client_id, form))

    async def _handle_gui_form_reset(
        self, client_id: ClientId, message: _messages.GuiFormResetMessage
    ) -> None:
        found = self._form_for(client_id, message.uuid)
        # Only a visible regular form draws a Reset.
        if found is not None and found[0].visible and not found[0].mini:
            found[0].reset_form()

    def _queue_to_client(self, client_id: ClientId, message: _messages.Message) -> bool:
        """Send upload flow control to the uploading browser only."""
        client = self._resolve_client(client_id)
        return client is not None and client._websock_connection.queue_message(message) is not False

    def _abort_upload(self, client_id: ClientId, transfer_uuid: str, reason: str) -> None:
        self._queue_to_client(
            client_id, _messages.FileTransferAbort(transfer_uuid=transfer_uuid, reason=reason)
        )

    def _handle_file_transfer_start(
        self, client_id: ClientId, message: _messages.FileTransferStartUpload
    ) -> Coroutine[Any, Any, None] | None:
        transfer_uuid = message.transfer_uuid
        if not _valid_protocol_identifier(transfer_uuid):
            return None  # Not even an abort can name this transfer.
        with self._lock:
            handle = self._handles.get(message.source_component_uuid)
            # Every GUI API receives the message; only the owner responds.
            if not isinstance(handle, GuiUploadButtonHandle):
                return None
            try:
                validate_file_display_name(message.filename)
                metadata_valid = (
                    message.size_bytes >= 0
                    and message.part_count == -(-message.size_bytes // _FILE_UPLOAD_PART_BYTES)
                    and _valid_mime_type(message.mime_type)
                )
            except (TypeError, ValueError):
                metadata_valid = False
            if not metadata_valid:
                reason = "Invalid upload metadata."
            elif message.size_bytes > _FILE_UPLOAD_MAX_BYTES:
                reason = "Upload exceeds the 64 MiB limit."
            elif (client_id, transfer_uuid) in self._uploads or any(
                key[0] == client_id and upload.handle is handle
                for key, upload in self._uploads.items()
            ):
                reason = "An upload is already active for this control."
            else:
                upload = _Upload(handle, message.filename, message.size_bytes)
                self._uploads[(client_id, transfer_uuid)] = upload
                return self._acknowledge_upload(client_id, transfer_uuid, upload)
            self._abort_upload(client_id, transfer_uuid, reason)
            return None

    def _handle_file_transfer_part(
        self, client_id: ClientId, message: _messages.FileTransferPart
    ) -> Coroutine[Any, Any, None] | None:
        key = (client_id, message.transfer_uuid)
        with self._lock:
            upload = self._uploads.get(key)
            if upload is None:
                return None
            received = len(upload.content)
            if not (
                message.source_component_uuid == upload.handle.id
                and message.part_index == received // _FILE_UPLOAD_PART_BYTES
                and isinstance(message.content, bytes)
                and len(message.content) == min(_FILE_UPLOAD_PART_BYTES, upload.size - received) > 0
            ):
                del self._uploads[key]
                self._abort_upload(client_id, message.transfer_uuid, "Invalid upload part.")
                return None
            upload.content.extend(message.content)
            return self._acknowledge_upload(client_id, message.transfer_uuid, upload)

    def _acknowledge_upload(
        self, client_id: ClientId, transfer_uuid: str, upload: _Upload
    ) -> Coroutine[Any, Any, None] | None:
        """Acknowledge an upload's progress, committing its value once complete.
        Disabling or hiding the button aborts the upload."""
        if not upload.handle._accepts_input():
            self._uploads.pop((client_id, transfer_uuid), None)
            self._abort_upload(client_id, transfer_uuid, "Upload target unavailable.")
            return None
        done = len(upload.content) == upload.size
        acknowledged = self._queue_to_client(
            client_id,
            FileTransferPartAck(
                source_component_uuid=upload.handle.id,
                transfer_uuid=transfer_uuid,
                transferred_bytes=len(upload.content),
                total_bytes=upload.size,
            ),
        )
        if done or not acknowledged:
            self._uploads.pop((client_id, transfer_uuid), None)
        if not done or not acknowledged:
            return None
        handle = upload.handle
        value = UploadedFile(upload.filename, bytes(upload.content))
        handle._impl.value = value
        handle._impl.update_timestamp = time.time()
        callbacks = tuple(handle._impl.callbacks)
        return self._run_upload_callbacks(client_id, handle, value, callbacks)

    async def _run_upload_callbacks(
        self,
        client_id: ClientId,
        handle: GuiUploadButtonHandle,
        value: UploadedFile,
        callbacks: tuple[Callable[..., Any], ...],
    ) -> None:
        client = self._resolve_client(client_id)
        if client is None:
            return
        event = GuiEvent(client, client_id, handle, value)
        await self._run_callbacks(callbacks, event)

    def _handle_file_transfer_abort(
        self, client_id: ClientId, message: _messages.FileTransferAbort
    ) -> None:
        """Release a browser-cancelled or timed-out upload."""
        with self._lock:
            self._uploads.pop((client_id, message.transfer_uuid), None)

    def _discard_file_uploads(
        self,
        *,
        client_id: ClientId | None = None,
        source_component_uuid: str | None = None,
    ) -> None:
        """Discard incomplete uploads for a disconnected client or removed button."""
        with self._lock:
            for key, upload in tuple(self._uploads.items()):
                if (client_id is None or key[0] == client_id) and (
                    source_component_uuid is None or upload.handle.id == source_component_uuid
                ):
                    del self._uploads[key]

    def _retire_scope(self) -> None:
        """Retire every handle without messages, after disconnect or server shutdown."""
        with self._lock:
            if self._terminal:
                return
            self._terminal = True
            for handle in self._handles.values():
                handle._impl.removed = True
            self._handles.clear()
            self._root_children.clear()
            self._uploads.clear()
            self._callback_queue.clear()
        self._discard_preview_work()

    def _discard_client_work(self, client_id: ClientId) -> None:
        """Discard work owned by a browser that has disconnected."""
        self._discard_file_uploads(client_id=client_id)
        self._discard_preview_work(client_id=client_id)

    async def _handle_command_trigger(
        self, client_id: ClientId, message: _messages.CommandTriggerMessage
    ) -> None:
        """Run a triggered command's callbacks."""
        client = self._resolve_client(client_id)
        if client is None:
            return
        with self._lock:
            handle = self._handles.get(message.uuid)
            if not isinstance(handle, CommandHandle) or handle._impl.removed or handle.disabled:
                return
            callbacks = tuple(handle._impl.callbacks)
        event = CommandEvent(client, client_id, handle)
        await self._run_callbacks(callbacks, event)

    async def _handle_gui_close_modal(
        self, client_id: ClientId, message: _messages.GuiCloseModalMessage
    ) -> None:
        """A client dismissed a modal: close it for every client. Absent when
        it was already closed."""
        del client_id
        with self._lock:
            handle = self._handles.get(message.uuid)
            if isinstance(handle, GuiModalHandle) and not handle._impl.removed:
                handle.close()

    def _get_container_uuid(self) -> str:
        """Container that new GUI elements in this execution context belong to."""
        stack = self._container_stack.get()
        return stack[-1] if stack else self._root

    def _push_container_uuid(self, container_uuid: str) -> None:
        """Direct new GUI elements in this context into ``container_uuid``."""
        self._container_stack.set((*self._container_stack.get(), container_uuid))

    def _pop_container_uuid(self) -> None:
        """Undo the matching :meth:`_push_container_uuid`."""
        stack = self._container_stack.get()
        if not stack:
            raise RuntimeError("GUI container stack is empty.")
        self._container_stack.set(stack[:-1])

    def reset(self) -> None:
        """Remove every GUI element, modal, command and notification in this scope."""
        with self._lock:
            self._check_active_locked()
            top = [
                handle
                for handle in self._handles.values()
                if handle._impl.parent_container_id in (self._root, None)
            ]
            if top:
                self._websock_interface.queue_messages_or_raise(
                    [handle._removal_message() for handle in top]
                )
            for handle in top:
                handle._retire()

    def configure_theme(
        self,
        *,
        control_layout: Literal["floating", "left", "right"] = "left",
        theme: Literal["auto", "light", "dark"] | None = None,
    ) -> None:
        """Configure the viewer's appearance, for the whole workspace.

        Args:
            control_layout: Where the control panel starts: docked to the
                ``"left"`` or ``"right"`` edge, or ``"floating"`` over the
                canvas. Viewers can still move or collapse it, and phones
                always show it as a bottom sheet.
            theme: The viewer's starting Theme setting, which viewers can
                change. ``None`` or ``"auto"`` follows each browser's OS.
        """
        if type(control_layout) is not str or control_layout not in ("floating", "left", "right"):
            raise ValueError("control_layout must be 'floating', 'left', or 'right'.")
        if theme is not None and (type(theme) is not str or theme not in ("auto", "light", "dark")):
            raise ValueError("theme must be None, 'auto', 'light', or 'dark'.")
        self._websock_interface.queue_message_or_raise(
            _messages.ThemeConfigurationMessage(
                control_layout=control_layout,
                theme="auto" if theme is None else theme,
            ),
        )

    def add_notification(
        self,
        title: str,
        body: str = "",
        *,
        loading: bool = False,
        with_close_button: bool = True,
        auto_close_seconds: float | None = 5.0,
    ) -> NotificationHandle:
        """Show a notification to every client in this scope, on whichever page
        each has selected.

        Args:
            title: Title of the notification.
            body: Body text.
            loading: Whether to show a loading indicator.
            with_close_button: Whether the viewer can close it.
            auto_close_seconds: Delay before it closes itself; ``None`` or ``0``
                keeps it until it is dismissed, removed or updated.
        """
        with self._lock:
            handle = self._add(
                NotificationHandle,
                _messages.NotificationProps(
                    title=title,
                    body=body,
                    loading=loading,
                    with_close_button=with_close_button,
                    auto_close_seconds=auto_close_seconds,
                ),
                parent=None,
            )
            handle._restart_expiry()
        return handle

    def add_command(
        self,
        label: str,
        callback: Callable[[], Any] | None = None,
        *,
        description: str | None = None,
        hotkey: _messages.HotkeyKey | None = None,
        modifier: _messages.KeyModifier | None = None,
        icon: IconName | None = None,
        disabled: bool = False,
    ) -> CommandHandle:
        """Register a command in the command palette, for this scope's clients
        while this page is selected. Experimental: this API may change.

        Args:
            label: Label shown in the palette.
            callback: Optional function of no arguments to run when the command
                is triggered; :meth:`CommandHandle.on_trigger` passes the event.
            description: Optional text shown below the label.
            hotkey: Optional key that triggers the command, such as ``"K"``.
            modifier: Modifiers the hotkey requires: ``"cmd/ctrl"`` (either
                key), ``"shift"``, ``"cmd/ctrl+shift"`` and so on; ``None``
                requires none. Needs ``hotkey``. The viewer's own shortcuts,
                Cmd/Ctrl+K, Cmd/Ctrl+Shift+P, Cmd/Ctrl+E and Escape, are
                reserved.
            icon: Optional icon shown beside the label.
            disabled: Whether the command is listed but cannot be triggered.
        """
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        handle = self._add(
            CommandHandle,
            _messages.CommandProps(
                label=label,
                description=description,
                hotkey=hotkey,
                modifier=modifier,
                _icon_html=None,
                disabled=disabled,
            ),
            parent=self._root,
            icon=icon,
        )
        if callback is not None:
            handle.on_trigger(lambda _: callback())
        return handle

    def add_folder(
        self,
        label: str | None,
        *,
        order: float | None = None,
        expand_by_default: bool = True,
        popup: bool = False,
        visible: bool = True,
    ) -> GuiFolderHandle:
        """Add a folder; fill it inside ``with folder:``.

        Args:
            label: Folder header, or None for a headerless group.
            order: Optional ordering, smallest values first.
            expand_by_default: Whether the folder starts open. Ignored without
                a label or with ``popup``.
            popup: Draw the folder as one labelled row whose children open in a
                popout. Needs a label.
            visible: Whether the folder is visible.
        """
        return self._add_control(
            GuiFolderHandle,
            order=order,
            label=label,
            expand_by_default=expand_by_default,
            popup=popup,
            visible=visible,
        )

    def add_form(
        self,
        *,
        label: str | None = None,
        mini: bool = False,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiFormHandle:
        """Add a form, whose fields are submitted together; see
        :class:`GuiFormHandle`. Fill it inside ``with form:``.

        Example::

            with server.gui.add_form(mini=True) as ask:
                query = server.gui.add_text("Search", "")

            @ask.on_submit
            def _(event):
                run_search(query.value)

        Args:
            label: Label beside the button that opens the form. Without one,
                the button takes the whole row. Ignored for a mini form.
            mini: Wrap exactly one direct editable field, drawn as that field's
                row with a send button and no popout or Reset. Anything else
                added inside raises :class:`ValueError`.
            order: Optional ordering, smallest values first.
            visible: Whether the form is visible.
        """
        # Nested <form> elements are invalid HTML. Modals render in a separate
        # portal, where the walk stops and a fresh <form> is well-formed.
        if self._ancestor_form(self._get_container_uuid()) is not None:
            raise ValueError("Nested forms are not supported.")
        return self._add_control(
            GuiFormHandle, order=order, label=label, visible=visible, mini=mini
        )

    def add_modal(
        self,
        title: str,
        *,
        order: float | None = None,
    ) -> GuiModalHandle:
        """Show a modal window over whichever page each viewer has selected;
        fill it inside ``with modal:``.

        Args:
            title: Title of the modal.
            order: Optional ordering, smallest values first.
        """
        return self._add(
            GuiModalHandle,
            None,
            parent=None,
            attributes={"_order": self._apply_default_order(order), "_title": title},
        )

    def add_tab_group(
        self,
        *,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiTabGroupHandle:
        """Add a tab group; add tabs with :meth:`GuiTabGroupHandle.add_tab`.

        Args:
            order: Optional ordering, smallest values first.
            visible: Whether the tab group is visible.
        """
        return self._add_control(GuiTabGroupHandle, order=order, visible=visible)

    def add_html(
        self,
        content: str,
        *,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiHtmlHandle:
        """Add trusted raw HTML.

        The browser injects it unsanitized, so it can act with the page's
        authority: never pass untrusted input without sanitizing it.

        Args:
            content: Trusted HTML to display.
            order: Optional ordering, smallest values first.
            visible: Whether the HTML is visible.
        """
        return self._add_control(GuiHtmlHandle, order=order, content=content, visible=visible)

    def add_playback(
        self,
        label: str | None = None,
        *,
        duration: float,
        time: float = 0.0,
        playing: bool = False,
        speed: float = 1.0,
        loop: bool = True,
        fps: float | None = None,
        buffering: bool = False,
        disabled: bool = False,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiPlaybackHandle:
        """Add play, pause, seek, speed and loop controls for a timeline that
        Python owns; see :class:`GuiPlaybackHandle`. For videos, whose clock the
        browser owns, use :meth:`add_video_controls`.

        Browser commands reach ``handle.on_update``. Publish progress with
        ``handle.time = seconds`` or ``handle.advance(elapsed_seconds)``. State
        is shared on a page's ``gui`` and private on ``client.gui``.

        Args:
            label: Label for a compact row, or None for a full row that also
                has frame steps and the time.
            duration: Length in seconds; 0 disables the controls until content
                is ready.
            time: Starting time in seconds.
            playing: Whether the timeline starts playing.
            speed: Playback rate.
            loop: Whether playback wraps at the end.
            fps: Frame rate, which enables frame stepping.
            buffering: Whether content is being prepared; pause and seek still work.
            disabled: Whether the controls are disabled.
            order: Optional ordering, smallest values first.
            visible: Whether the controls are visible.
        """
        return self._add_control(
            GuiPlaybackHandle,
            order=order,
            label=label,
            visible=visible,
            disabled=disabled,
            time=time,
            duration=duration,
            playing=playing,
            speed=speed,
            loop=loop,
            fps=fps,
            buffering=buffering,
        )

    def add_video_controls(
        self,
        label: str | None = None,
        *,
        sync_group: str,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiVideoControlsHandle:
        """Add playback controls for a group of videos.

        Playback belongs to each browser, independently of Python and other
        viewers; :meth:`GuiVideoControlsHandle.on_timeline` reports it to
        Python. Hiding or removing the controls does not stop the videos.

        Args:
            label: Label for a compact row of play, seek, speed and loop, or
                None for a full row that also has frame steps and the time.
                Frame steps need every video to declare the same ``fps``.
            sync_group: The group, which videos join by passing the same
                ``sync_group``; nonempty, at most 1,024 UTF-16 units.
            order: Optional ordering, smallest values first.
            visible: Whether the controls are visible.
        """
        return self._add_control(
            GuiVideoControlsHandle,
            order=order,
            label=label,
            sync_group=sync_group,
            visible=visible,
            _timeline=False,
        )

    def add_divider(
        self,
        *,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiDividerHandle:
        """Add a horizontal divider line.

        Args:
            order: Optional ordering, smallest values first.
            visible: Whether the divider is visible.
        """
        return self._add_control(GuiDividerHandle, order=order, visible=visible)

    def add_image(
        self,
        image: np.ndarray,
        *,
        label: str | None = None,
        format: Literal["auto", "png", "jpeg"] = "auto",
        jpeg_quality: int | None = None,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiImageHandle:
        """Add an image.

        Args:
            image: Image array.
            label: Optional label.
            format: Transport format; ``"auto"`` uses PNG for RGBA images and
                JPEG for RGB.
            jpeg_quality: JPEG quality, when JPEG is used.
            order: Optional ordering, smallest values first.
            visible: Whether the image is visible.
        """
        _validate_image_encoding_options(format, jpeg_quality)
        snapshot, resolved_format, data = prepare_image(image, format, jpeg_quality)
        return self._add_control(
            GuiImageHandle,
            order=order,
            label=label,
            _data=data,
            _format=resolved_format,
            visible=visible,
            attributes={"_image": snapshot, "_jpeg_quality": jpeg_quality, "_user_format": format},
        )

    def add_plotly(
        self,
        figure: go.Figure,
        *,
        config: Mapping[str, Any] | None = None,
        aspect: float = 1.0,
        order: float | None = None,
        visible: bool = True,
    ) -> GuiPlotlyHandle:
        """Add a Plotly figure. Requires the ``plotly`` package.

        Args:
            figure: Figure to display. The handle keeps a JSON snapshot, not
                this object. A figure without a template, or with Plotly's
                default, follows the viewer's light or dark theme.
            config: Plotly config, such as ``{"displayModeBar": False}``; see
                https://plotly.com/javascript/configuration-options/
            aspect: Width-to-height ratio of the plot.
            order: Optional ordering, smallest values first.
            visible: Whether the plot is visible.
        """
        config = plotly_config(config)
        json_str = plotly_json(figure, config)
        self._server._ensure_plotly_runtime()
        return self._add_control(
            GuiPlotlyHandle,
            order=order,
            _plotly_json_str=json_str,
            _theme_templates=plotly_theme_templates(),
            aspect=aspect,
            visible=visible,
            attributes={"_config": config},
        )

    @overload
    def add_button(
        self,
        text: str,
        *,
        label: str | None = None,
        color: Literal["default", "inverse"] = "default",
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        merge: bool | Sequence[bool] = True,
        icon: IconName | None = None,
        order: float | None = None,
    ) -> GuiButtonHandle: ...

    @overload
    def add_button(
        # A list or tuple rather than `Sequence[str]`, which `str` satisfies too.
        self,
        text: list[str] | tuple[str, ...],
        *,
        label: str | None = None,
        color: ButtonColor | Sequence[ButtonColor] = "default",
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        merge: bool | Sequence[bool] = True,
        icon: None = None,
        order: float | None = None,
    ) -> GuiButtonGroupHandle: ...

    def add_button(
        self,
        text: str | Sequence[str],
        *,
        label: str | None = None,
        color: ButtonColor | Sequence[ButtonColor] = "default",
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        merge: bool | Sequence[bool] = True,
        icon: IconName | None = None,
        order: float | None = None,
    ) -> GuiButtonHandle | GuiButtonGroupHandle:
        """Add a button, or a row of them.

        A single button's value becomes True on each press. A row's value is
        the option last pressed; nothing stays pressed, so pressing an option
        twice fires ``on_click`` twice.

        Args:
            text: Text on the button, or a sequence for a row with one button
                per entry, whose value starts on the first.
            label: Optional row label. Without one, the button takes the
                panel's whole width.
            color: ``"default"`` is raised off the panel (in a merged row it
                rests flat until hovered); ``"inverse"`` fills with the accent,
                for a panel's main action. A row takes one role, or a sequence
                with one per button.
            disabled: Whether the button is disabled.
            visible: Whether the button is visible.
            hint: Optional hint shown on hover.
            merge: Whether neighbouring buttons in a row share one segmented
                track. A row takes one bool, or a sequence with one per gap.
            icon: Optional icon, for a single button.
            order: Optional ordering, smallest values first.
        """
        if not isinstance(text, str):
            if icon is not None:
                raise ValueError("icon= is for a single button, not a row.")
            options = tuple(text)
            return self._add_control(
                GuiButtonGroupHandle,
                options[0] if options else None,
                order=order,
                label=label,
                hint=hint,
                disabled=disabled,
                visible=visible,
                color=color,
                options=options,
                merge=merge,
            )
        if not isinstance(merge, bool) or not isinstance(color, str):
            raise ValueError("color= and merge= take one value for a single button.")
        return self._add_button(
            GuiButtonHandle,
            text,
            label=label,
            color=color,
            disabled=disabled,
            visible=visible,
            hint=hint,
            icon=icon,
            order=order,
        )

    def _add_button(
        self,
        handle_type: type[THandle],
        text: str,
        *,
        label: str | None,
        color: ButtonColor,
        disabled: bool,
        visible: bool,
        hint: str | None,
        icon: IconName | None,
        order: float | None,
        prefetch: bool = False,
        attributes: Mapping[str, Any] | None = None,
    ) -> THandle:
        """A single button, or a file button built on one."""
        return self._add_control(
            handle_type,
            False,
            order=order,
            icon=icon,
            attributes=attributes,
            label=label,
            hint=hint,
            visible=visible,
            disabled=disabled,
            text=text,
            color=color,
            _icon_html=None,
            _hold_callback_freqs=(),
            _prefetch=prefetch,
            _busy=False,
        )

    def add_upload_button(
        self,
        text: str,
        *,
        label: str | None = None,
        color: Literal["default", "inverse"] = "default",
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        icon: IconName | None = None,
        mime_type: str = "*/*",
        order: float | None = None,
    ) -> GuiUploadButtonHandle:
        """Add a button that uploads a file from the browser.

        The value is the last :class:`UploadedFile`, and ``on_upload``
        callbacks run once each upload completes. Files are limited to 64 MiB;
        disabling or hiding the button aborts an upload in progress.

        Args:
            text: Text on the button.
            label: Optional row label; see :meth:`add_button`.
            color: ``"default"`` or ``"inverse"``; see :meth:`add_button`.
            disabled: Whether the button is disabled.
            visible: Whether the button is visible.
            hint: Optional hint shown on hover.
            icon: Optional icon.
            mime_type: MIME type filter for the files offered.
            order: Optional ordering, smallest values first.
        """
        return self._add_control(
            GuiUploadButtonHandle,
            UploadedFile("", b""),
            order=order,
            icon=icon,
            label=label,
            hint=hint,
            visible=visible,
            disabled=disabled,
            text=text,
            color=color,
            _icon_html=None,
            mime_type=mime_type,
        )

    def add_download_button(
        self,
        text: str,
        content: FileContent,
        *,
        filename: str | None = None,
        label: str | None = None,
        color: Literal["default", "inverse"] = "default",
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        icon: IconName | None = None,
        order: float | None = None,
    ) -> GuiDownloadButtonHandle:
        """Add a button that saves a file on the client that presses it.

        The button stays busy until the file is out, so one press sends one
        file. To send a file at another moment, or as a link, use
        :meth:`ClientHandle.send_file_download`.

        Args:
            text: Text on the button.
            content: Bytes; a :class:`~pathlib.Path`, read and streamed on
                each press; or a synchronous function of the click event
                returning either, run in the callback thread pool.
            filename: Name to save under; optional only for a path, whose
                name is the default.
            label: Optional row label; see :meth:`add_button`.
            color: ``"default"`` or ``"inverse"``; see :meth:`add_button`.
            disabled: Whether the button is disabled.
            visible: Whether the button is visible.
            hint: Optional hint shown on hover.
            icon: Optional icon.
            order: Optional ordering, smallest values first.
        """
        return self._add_button(
            GuiDownloadButtonHandle,
            text,
            label=label,
            color=color,
            disabled=disabled,
            visible=visible,
            hint=hint,
            icon=icon,
            order=order,
            attributes={"_content": _file_content(content, filename), "_filename": filename},
        )

    def add_preview_button(
        self,
        text: str,
        content: FileContent,
        *,
        filename: str | None = None,
        label: str | None = None,
        color: Literal["default", "inverse"] = "default",
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        icon: IconName | None = None,
        max_bytes: int = PREVIEW_MAX_BYTES,
        order: float | None = None,
    ) -> GuiPreviewButtonHandle:
        """Add a button that shows a file in a dialog on the client that
        presses it.

        The viewer follows the type of ``filename``: text, Markdown (rendered
        as GitHub renders it, with a table of contents when wide enough),
        images, audio, video, PDF, or else a card offering a download. Local
        Markdown images resolve relative to the document's directory. A path's
        dialog follows the file as it changes on disk, keeping its place; the
        dialog's reload button fetches bytes or a function's result again.

        Args:
            text: Text on the button.
            content: What to show, as in :meth:`add_download_button`.
            filename: Name to show it under, whose extension picks the viewer;
                optional only for a path, whose name is the default.
            label: Optional row label; see :meth:`add_button`.
            color: ``"default"`` or ``"inverse"``; see :meth:`add_button`.
            disabled: Whether the button is disabled.
            visible: Whether the button is visible.
            hint: Optional hint shown on hover.
            icon: Optional icon.
            max_bytes: Size past which the file is not sent and the viewer is
                told why.
            order: Optional ordering, smallest values first.
        """
        _validate_nonnegative_integer(max_bytes, "max_bytes")
        return self._add_button(
            GuiPreviewButtonHandle,
            text,
            label=label,
            color=color,
            disabled=disabled,
            visible=visible,
            hint=hint,
            icon=icon,
            order=order,
            prefetch=True,
            attributes={
                "_content": _file_content(content, filename),
                "_filename": filename,
                "_max_bytes": max_bytes,
            },
        )

    def add_toggle(
        self,
        text: Sequence[str],
        *,
        initial_value: str | Sequence[str] | None = None,
        label: str | None = None,
        color: ButtonColor | Sequence[ButtonColor] = "default",
        multiple: bool = False,
        required: bool | None = None,
        merge: bool | Sequence[bool] = True,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiToggleGroupHandle:
        """Add a row of toggles: buttons that stay pressed.

        The value is the tuple of options that are on. For one true/false
        value, use :meth:`add_checkbox`.

        Args:
            text: The options, one toggle each.
            initial_value: The option or options that start on. Unset, a
                required row starts on its first option and others start empty.
            label: Optional row label; see :meth:`add_button`.
            color: Colorway; see :meth:`add_button`.
            multiple: Whether several options may be on at once. Without it,
                turning one on turns the others off.
            required: Whether one option must stay on. Unset, a single-choice
                row requires one, like a radio group, and a ``multiple`` row
                does not, like checkboxes.
            merge: Whether neighbouring toggles share a track; see :meth:`add_button`.
            disabled: Whether the toggles are disabled.
            visible: Whether the toggles are visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        if isinstance(text, str):
            raise ValueError(
                "add_toggle() takes a sequence of options; for one true/false value,"
                " use add_checkbox()."
            )
        options = tuple(text)
        required = (not multiple) if required is None else required
        if initial_value is None:
            initial_value = options[:1] if required else ()
        return self._add_control(
            GuiToggleGroupHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            color=color,
            options=options,
            multiple=multiple,
            required=required,
            merge=merge,
        )

    def add_checkbox(
        self,
        label: str,
        initial_value: bool,
        *,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiCheckboxHandle:
        """Add a checkbox.

        Args:
            label: Label beside the checkbox.
            initial_value: Whether it starts checked.
            disabled: Whether the checkbox is disabled.
            visible: Whether the checkbox is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        return self._add_control(
            GuiCheckboxHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
        )

    def add_text(
        self,
        label: str | None,
        initial_value: str,
        *,
        editable: bool = True,
        markdown: bool = False,
        multiline: bool = False,
        rows: int | None = None,
        image_root: Path | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiTextHandle:
        """Add text for the viewer to edit or read.

        Prose in a panel is read-only, unlabelled Markdown::

            server.gui.add_text(None, "## Notes", editable=False, markdown=True)

        Markdown renders as GitHub renders it (CommonMark with GFM tables,
        task lists, strikethrough and autolinks, and GitHub's subset of inline
        HTML); nothing in it is evaluated.

        Args:
            label: Label beside the text, or None for text filling the row.
            initial_value: The text.
            editable: Whether the viewer can edit it.
            markdown: Whether to render the text as Markdown; read-only text only.
            multiline: Whether the text runs to several lines; otherwise one
                line is shown, ending in an ellipsis. Ignored for Markdown.
            rows: Fixed height in lines, which then scrolls; None lets an
                editable box take three lines and read-only text fit itself.
                Only with ``multiline``.
            image_root: Optional base directory for relative Markdown images.
            disabled: Whether an editable box is disabled.
            visible: Whether the text is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        if image_root is not None and not isinstance(image_root, Path):
            raise TypeError("image_root must be a pathlib.Path or None.")
        return self._add_control(
            GuiTextHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            visible=visible,
            disabled=disabled,
            multiline=multiline,
            rows=rows,
            editable=editable,
            markdown=markdown,
            _source="",
            attributes={"_image_root": image_root},
        )

    @overload
    def add_list(
        self,
        label: str | None = None,
        initial_value: Sequence[str] = (),
        *,
        mark: None = None,
        frozen: bool = False,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiListHandle[tuple[str, ...]]: ...

    @overload
    def add_list(
        self,
        label: str | None = None,
        initial_value: Sequence[str | tuple[str, bool]] = (),
        *,
        mark: Literal["check", "radio"],
        frozen: bool = False,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiListHandle[tuple[tuple[str, bool], ...]]: ...

    def add_list(
        self,
        label: str | None = None,
        initial_value: Sequence[str | tuple[str, bool]] = (),
        *,
        mark: Literal["check", "radio"] | None = None,
        frozen: bool = False,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiListHandle[Any]:
        """Add an editable list of text rows, each optionally marked.

        Viewers can edit, add, remove and drag rows; each change reports the
        whole tuple. With a mark, the value holds one ``(text, marked)`` pair
        per row::

            items = server.gui.add_list("Preflight", ["Fuel", ("Doors", True)], mark="check")
            items.marked  # ("Doors",)

        Args:
            label: Optional row label. Without one, the list takes the panel's
                whole width.
            initial_value: The rows: strings, or with a mark also
                ``(text, marked)`` pairs, where a bare string is unmarked.
            mark: What each row carries: nothing, a ``"check"`` box, or a
                ``"radio"`` button of which at most one is selected.
            frozen: Fix the rows' number and order, and with a mark their text.
            disabled: Whether the list is disabled.
            visible: Whether the list is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        return self._add_control(
            GuiListHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            mark=mark,
            frozen=frozen,
        )

    def add_number(
        self,
        label: str,
        initial_value: IntOrFloat,
        *,
        min: IntOrFloat | None = None,
        max: IntOrFloat | None = None,
        step: IntOrFloat | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiNumberHandle[IntOrFloat]:
        """Add a number input.

        Args:
            label: Label beside the input.
            initial_value: Starting value.
            min: Optional minimum.
            max: Optional maximum.
            step: Step size; inferred from the other numbers when unset.
            disabled: Whether the input is disabled.
            visible: Whether the input is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        value = _validate_number(initial_value, "initial_value")
        # Browser edits are cast to the type of the stored value, so an int
        # value with float bounds would truncate every edit. Promote it.
        if type(value) is int and float in (type(min), type(max), type(step)):
            value = float(value)
        if step is None:
            step = cast(
                IntOrFloat,
                builtins.min(_compute_step(value), _compute_step(min), _compute_step(max)),
            )
        return self._add_control(
            GuiNumberHandle,
            value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            precision=_compute_precision_digits(step),
            step=step,
            min=min,
            max=max,
        )

    @overload
    def add_vector(
        self,
        label: str,
        initial_value: tuple[float, float],
        *,
        min: tuple[float, float] | None = None,
        max: tuple[float, float] | None = None,
        step: float | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiVectorHandle[tuple[float, float]]: ...

    @overload
    def add_vector(
        self,
        label: str,
        initial_value: tuple[float, float, float],
        *,
        min: tuple[float, float, float] | None = None,
        max: tuple[float, float, float] | None = None,
        step: float | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiVectorHandle[tuple[float, float, float]]: ...

    @overload
    def add_vector(
        self,
        label: str,
        initial_value: np.ndarray,
        *,
        min: tuple[float, ...] | np.ndarray | None = None,
        max: tuple[float, ...] | np.ndarray | None = None,
        step: float | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiVectorHandle[tuple[float, ...]]: ...

    def add_vector(
        self,
        label: str,
        initial_value: tuple[float, ...] | np.ndarray,
        *,
        min: tuple[float, ...] | np.ndarray | None = None,
        max: tuple[float, ...] | np.ndarray | None = None,
        step: float | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiVectorHandle[Any]:
        """Add an input for a vector of two or three components.

        Args:
            label: Label beside the input.
            initial_value: Starting value, whose length the vector keeps.
            min: Optional minimum of each component.
            max: Optional maximum of each component.
            step: Step size; inferred from the other numbers when unset.
            disabled: Whether the input is disabled.
            visible: Whether the input is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        if step is None:
            components = [
                *initial_value,
                *(() if min is None else min),
                *(() if max is None else max),
            ]
            step = builtins.min(_compute_step(float(x)) for x in components)
        return self._add_control(
            GuiVectorHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            min=min,
            max=max,
            step=step,
            precision=_compute_precision_digits(step),
        )

    @overload
    def add_dropdown(
        self,
        label: str,
        options: Sequence[TLiteralString],
        *,
        initial_value: TLiteralString | None = None,
        disabled: bool = False,
        visible: bool = True,
        searchable: bool = False,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiDropdownHandle[TLiteralString]: ...

    @overload
    def add_dropdown(
        self,
        label: str,
        options: Sequence[TString],
        *,
        initial_value: TString | None = None,
        disabled: bool = False,
        visible: bool = True,
        searchable: bool = False,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiDropdownHandle[TString]: ...

    def add_dropdown(
        self,
        label: str,
        options: Sequence[TLiteralString] | Sequence[TString],
        *,
        initial_value: TLiteralString | TString | None = None,
        disabled: bool = False,
        visible: bool = True,
        searchable: bool = False,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiDropdownHandle[Any]:
        """Add a dropdown.

        Args:
            label: Label beside the dropdown.
            options: Options to choose from.
            initial_value: Starting option; the first when unset.
            disabled: Whether the dropdown is disabled.
            visible: Whether the dropdown is visible.
            searchable: Whether the open dropdown has a search box, for lists
                too long to scan. Without one, the open list keeps the selected
                option under the cursor.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        return self._add_control(
            GuiDropdownHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            options=options,
            searchable=searchable,
        )

    def add_progress_bar(
        self,
        initial_value: float,
        *,
        visible: bool = True,
        animated: bool = False,
        order: float | None = None,
    ) -> GuiProgressBarHandle:
        """Add a progress bar.

        Args:
            initial_value: Starting percentage, from 0 to 100; assign the
                handle's ``value`` to move it.
            visible: Whether the bar is visible.
            animated: Whether the bar shows an animated loading state.
            order: Optional ordering, smallest values first.
        """
        return self._add_control(
            GuiProgressBarHandle,
            order=order,
            value=initial_value,
            animated=animated,
            visible=visible,
        )

    def add_slider(
        self,
        label: str,
        initial_value: IntOrFloat,
        *,
        min: IntOrFloat,
        max: IntOrFloat,
        step: IntOrFloat,
        marks: tuple[IntOrFloat | tuple[IntOrFloat, str], ...] | None = None,
        show_value: bool = False,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiSliderHandle[IntOrFloat]:
        """Add a slider.

        Args:
            label: Label beside the slider.
            initial_value: Starting value.
            min: Minimum value.
            max: Maximum value.
            step: Step size.
            marks: Optional marks below the slider, each a number or a
                ``(number, label)`` pair.
            show_value: Whether to show an editable number box beside the slider.
            disabled: Whether the slider is disabled.
            visible: Whether the slider is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        value = initial_value
        # Browser edits are cast to the type of the stored value, so an int
        # value with float bounds would truncate every edit. Promote it.
        if type(value) is int and float in (type(min), type(max), type(step)):
            value = float(value)
        return self._add_control(
            GuiSliderHandle,
            value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            min=min,
            max=max,
            step=step,
            precision=_compute_precision_digits(step),
            show_value=show_value,
            marks=marks,
        )

    def add_multi_slider(
        self,
        label: str,
        initial_value: tuple[IntOrFloat, ...],
        *,
        min: IntOrFloat,
        max: IntOrFloat,
        step: IntOrFloat,
        min_range: IntOrFloat | None = None,
        fixed_endpoints: bool = False,
        marks: tuple[IntOrFloat | tuple[IntOrFloat, str], ...] | None = None,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiMultiSliderHandle[IntOrFloat]:
        """Add a slider with several thumbs.

        Args:
            label: Label beside the slider.
            initial_value: Starting values, in ascending order.
            min: Minimum value.
            max: Maximum value.
            step: Step size.
            min_range: Optional minimum distance between neighbouring values.
            fixed_endpoints: Whether the first and last thumbs are fixed.
            marks: Optional marks below the slider, each a number or a
                ``(number, label)`` pair.
            disabled: Whether the slider is disabled.
            visible: Whether the slider is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        values = tuple(_validate_number(value, "initial_value entries") for value in initial_value)
        # As in add_slider, any float argument makes the values floats.
        if float in (type(min), type(max), type(step), type(min_range)):
            values = tuple(float(value) for value in values)
        return self._add_control(
            GuiMultiSliderHandle,
            values,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
            min=min,
            max=max,
            step=step,
            min_range=min_range,
            precision=_compute_precision_digits(step),
            fixed_endpoints=fixed_endpoints,
            marks=marks,
        )

    @overload
    def add_color(
        self,
        label: str,
        initial_value: tuple[float, float, float],
        *,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiColorHandle[tuple[int, int, int]]: ...

    @overload
    def add_color(
        self,
        label: str,
        initial_value: tuple[float, float, float, float],
        *,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiColorHandle[tuple[int, int, int, int]]: ...

    def add_color(
        self,
        label: str,
        initial_value: tuple[float, ...],
        *,
        disabled: bool = False,
        visible: bool = True,
        hint: str | None = None,
        order: float | None = None,
    ) -> GuiColorHandle[Any]:
        """Add a color picker: RGB for three channels, RGBA for four.

        Args:
            label: Label beside the picker.
            initial_value: Starting color, whose channel count the picker
                keeps: integers in [0, 255], or floats in [0, 1] scaled to match.
            disabled: Whether the picker is disabled.
            visible: Whether the picker is visible.
            hint: Optional hint shown on hover.
            order: Optional ordering, smallest values first.
        """
        return self._add_control(
            GuiColorHandle,
            initial_value,
            order=order,
            label=label,
            hint=hint,
            disabled=disabled,
            visible=visible,
        )
