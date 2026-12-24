"""Per-browser API and ownership of outgoing file transfers."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Callable, ContextManager, Iterable
from uuid import uuid4

from . import _messages
from ._async_errors import print_async_errors
from ._file_transfer import (
    PREVIEW_MAX_BYTES,
    file_parts,
    format_bytes,
    guess_mime_type,
    validate_file_send,
)
from ._gui_api import GuiApi
from ._transport._websocket import WebsockClientConnection
from ._validation import StrictAttributes, validate_bool
from ._validation import validate_nonnegative_integer as _validate_nonnegative_integer

if TYPE_CHECKING:
    from ._server import Server


def send_downloads(
    clients: Iterable[ClientHandle],
    filename: str,
    content: bytes | Path,
    chunk_size: int,
    save_immediately: bool,
) -> None:
    """Check a download once, even with no clients, then send it to each."""
    filename, content = validate_file_send(filename, content, chunk_size)
    validate_bool(save_immediately, "save_immediately")
    disposition: _messages.FileDisposition = "save" if save_immediately else "link"
    for client in clients:
        client._run_file_transfer(
            functools.partial(client._send_file, filename, content, chunk_size, disposition)
        )


def send_previews(
    clients: Iterable[ClientHandle],
    filename: str,
    content: bytes | Path,
    chunk_size: int,
    max_bytes: int,
) -> None:
    """Check a preview once, even with no clients, then send it to each."""
    filename, content = validate_file_send(filename, content, chunk_size)
    _validate_nonnegative_integer(max_bytes, "max_bytes")
    for client in clients:
        client._send_preview(filename, content, chunk_size=chunk_size, max_bytes=max_bytes)


class ClientHandle(StrictAttributes):
    """A connected browser, with its own GUI."""

    def __init__(self, conn: WebsockClientConnection, server: Server) -> None:
        self._websock_connection = conn
        self._server = server
        self._gui = GuiApi(
            self,
            thread_executor=server._thread_executor,
            event_loop=conn.get_message_buffer().event_loop,
            page_id=server.pages.default.page_id,
            orders=server._gui_orders,
        )
        self._transfer_lock = threading.Lock()
        self._transfer_cancel_from_uuid: dict[str, threading.Event] = {}

    @property
    def gui(self) -> GuiApi:
        """This client's own GUI, which adds to its view of the default page."""
        return self._gui

    @property
    def client_id(self) -> int:
        """Unique ID of this connection."""
        return self._websock_connection.client_id

    def _cancel_outgoing_file_transfer(self, transfer_uuid: str) -> None:
        """Honor a browser abort, which is not echoed back."""
        with self._transfer_lock:
            cancelled = self._transfer_cancel_from_uuid.get(transfer_uuid)
        if cancelled is not None:
            cancelled.set()

    def flush(self) -> None:
        """Send this client's pending messages now; see :meth:`Server.flush`."""
        self._websock_connection.flush()

    def atomic(self) -> ContextManager[None]:
        """Hold this client's outgoing messages until the outermost ``with``
        block exits; see :meth:`Server.atomic`."""
        return self._websock_connection.atomic()

    def send_file_download(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int = 1024 * 1024,
        save_immediately: bool = False,
    ) -> None:
        """Send a file for this client to download.

        Args:
            filename: Name of the file, which also gives its MIME type.
            content: The bytes (a ``str`` is refused), or a path, streamed from
                the file opened when the transfer starts. Calls on the event
                loop or inside :meth:`atomic` send from a worker thread, which
                reports read errors.
            chunk_size: Positive part size, at most 8 MiB.
            save_immediately: Save the file at once, rather than offer a link in
                a notification.
        """
        send_downloads((self,), filename, content, chunk_size, save_immediately)

    def send_file_preview(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int = 1024 * 1024,
        max_bytes: int = PREVIEW_MAX_BYTES,
    ) -> None:
        """Open a file in a dialog on this client.

        Markdown, plain text, HTML and PDF documents show as
        :meth:`GuiApi.add_preview_button` describes, and any other file as a
        card offering a download.

        Args:
            filename: Name of the file, whose type picks the viewer.
            content: The bytes, or a path; see :meth:`send_file_download`.
            chunk_size: Positive part size, at most 8 MiB.
            max_bytes: Size above which the file is not sent and the client is
                told why; 64 MiB by default. The browser renders plain text
                and HTML only up to 16 MiB and Markdown up to 1 MiB, offering
                larger files as downloads.
        """
        send_previews((self,), filename, content, chunk_size, max_bytes)

    def _send_preview(
        self,
        filename: str,
        content: bytes | Path,
        *,
        chunk_size: int = 1024 * 1024,
        max_bytes: int = PREVIEW_MAX_BYTES,
        disposition: _messages.FileDisposition = "preview",
        source_uuid: str | None = None,
        source_version: str | None = None,
    ) -> None:
        """Send a checked preview; a preview button also names itself and its
        file's version, so the browser can ask it for the file again."""

        def send() -> None:
            rejected_size = self._send_file(
                filename,
                content,
                chunk_size,
                disposition,
                source_uuid=source_uuid,
                source_version=source_version,
                max_bytes=max_bytes,
            )
            if rejected_size is not None:
                if disposition in ("preview", "reload") and source_uuid is not None:
                    self._websock_connection.queue_message(
                        _messages.GuiPreviewCancelMessage(source_uuid)
                    )
                self.gui.add_notification(
                    "Too large to preview",
                    f"{filename} is {format_bytes(rejected_size)}, over the"
                    f" {format_bytes(max_bytes)} preview limit.",
                )

        self._run_file_transfer(send)

    def _run_file_transfer(self, send: Callable[[], object]) -> None:
        """Send now, or on a worker where waiting for transfer capacity would
        block the delivery that frees it: on the event loop, or in an atomic block."""
        buffer = self._websock_connection.get_message_buffer()
        try:
            on_event_loop = asyncio.get_running_loop() is buffer.event_loop
        except RuntimeError:
            on_event_loop = False
        if on_event_loop or buffer.file_transfer_must_be_deferred():
            self._server._thread_executor.submit(send).add_done_callback(print_async_errors)
        else:
            send()

    def _send_file(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int,
        disposition: _messages.FileDisposition,
        *,
        source_uuid: str | None = None,
        source_version: str | None = None,
        max_bytes: int | None = None,
    ) -> int | None:
        """Send one file; return its size instead when it exceeds ``max_bytes``."""
        connection = self._websock_connection
        buffer = connection.get_message_buffer()
        transfer_uuid = str(uuid4())
        cancelled = threading.Event()
        with self._transfer_lock:
            self._transfer_cancel_from_uuid[transfer_uuid] = cancelled
        started = False
        try:
            with file_parts(content, chunk_size) as (size_bytes, parts):
                if max_bytes is not None and size_bytes > max_bytes:
                    return size_bytes
                started = connection.queue_message(
                    _messages.FileTransferStartDownload(
                        disposition=disposition,
                        transfer_uuid=transfer_uuid,
                        filename=filename,
                        mime_type=guess_mime_type(filename),
                        part_count=-(-size_bytes // chunk_size),
                        size_bytes=size_bytes,
                        source_uuid=source_uuid,
                        source_version=source_version,
                    )
                )
                if not started:
                    return None
                if disposition == "preview":
                    # Open the loading dialog before disk reads or transfer
                    # backpressure can delay the first part.
                    self.flush()
                for index, part in enumerate(parts):
                    # Reserving waits on the browser, which may abort meanwhile.
                    if not buffer.reserve_file_bytes(len(part)):
                        return None
                    message = _messages.FileTransferPart(transfer_uuid, index, part)
                    if cancelled.is_set() or not connection.queue_reserved_file_message(
                        message, len(part)
                    ):
                        buffer.release_file_bytes(len(part))
                        return None
                    self.flush()
        except Exception:
            # Once a start is on the wire, an incomplete transfer needs a
            # terminal message, or the browser waits for it forever. A browser
            # cancellation already is that message and is not echoed.
            if started and not cancelled.is_set():
                with contextlib.suppress(Exception):
                    connection.queue_message(
                        _messages.FileTransferAbort(
                            transfer_uuid=transfer_uuid,
                            # Never disclose local paths or exception text.
                            reason="The server could not complete this transfer.",
                        )
                    )
                    self.flush()
            raise
        finally:
            with self._transfer_lock:
                del self._transfer_cancel_from_uuid[transfer_uuid]
        return None
