"""The server: workspace, connected clients and lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import math
import secrets
import threading
import time
from collections.abc import Coroutine, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, ContextManager, TypeVar, cast
from urllib.parse import urlsplit

from . import _client_autobuild, _messages
from ._async_errors import await_user_callback, print_async_errors
from ._client_handle import ClientHandle
from ._file_transfer import PREVIEW_MAX_BYTES, validate_file_send
from ._pages import Pages, _page_name_from_label
from ._share import CloudflaredTunnel, ShareTunnelError
from ._transport._auth import HttpPasswordGuard
from ._transport._http_assets import HttpAsset
from ._transport._http_security import (
    _canonical_hostname,
    _configured_allowed_hosts,
    _is_loopback_host,
)
from ._transport._websocket import ClientId, WebsockClientConnection, WebsockServer
from ._validation import (
    validate_layout_id,
    validate_nonnegative_integer,
    validate_positive_integer,
)

NoneOrCoroutine = TypeVar("NoneOrCoroutine", None, Coroutine)


class Server:
    """A Leika workspace, served to browsers over HTTP and a websocket.

    Each connection waits for the browser's receipt of one batch before sending
    the next, so pending updates coalesce: a slow connection gets fewer, newer
    frames.

    Args:
        host: Interface to bind. Wildcard binds accept localhost and IP-literal
            request hosts; add other names with ``allowed_hosts``.
        port: First port to try; occupied ports are skipped, and 0 lets the OS
            choose. ``port`` and :attr:`url` report the bound port.
        workspace_id: Identity under which browsers save their layouts.
        label: Name of the default page; "Main" when None or empty.
        password: Password for a login page guarding the client and websocket.
        allowed_hosts: Extra request host names, without ports, to accept. None
            reads the JSON array in ``$XDG_CONFIG_HOME/leika/allowed_hosts.json``
            (``~/.config`` by default), if present; a sequence replaces it, so
            ``[]`` disables it.
        allow_embedding: Allow the page in frames, such as :meth:`show` in a
            notebook. Pages deny framing by default.
        share: Also open a Cloudflare quick tunnel and print its public URL.
            Needs ``cloudflared`` on the PATH and a loopback ``host``, and always
            uses a password, generating and printing one if none is given.
        verbose: Print the URLs, and a generated password.
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8080,
        *,
        workspace_id: str = "default",
        label: str | None = None,
        password: str | None = None,
        allowed_hosts: Sequence[str] | None = None,
        allow_embedding: bool = False,
        share: bool = False,
        verbose: bool = True,
    ) -> None:
        canonical_host = _canonical_hostname(host) if type(host) is str else None
        if canonical_host is None:
            raise ValueError("host must be a valid DNS name or IP address.")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("port must be an integer from 0 to 65535.")
        workspace_id = validate_layout_id(workspace_id, "workspace_id")
        default_page_name = _page_name_from_label(label)
        if password is not None:
            if type(password) is not str:
                raise TypeError("password must be a string or None.")
            HttpPasswordGuard(password)
        for name, flag in (
            ("allow_embedding", allow_embedding),
            ("share", share),
            ("verbose", verbose),
        ):
            if type(flag) is not bool:
                raise TypeError(f"{name} must be a bool.")
        normalized_allowed_hosts = _configured_allowed_hosts(allowed_hosts)
        # A shared dashboard holds data worth a password, which a non-loopback
        # bind would send in the clear beside the encrypted tunnel.
        if share and not _is_loopback_host(canonical_host):
            raise ValueError(
                f"share=True reaches the dashboard through an encrypted tunnel, but"
                f" host={host!r} would also serve unencrypted HTTP to the local network."
                ' Bind host="127.0.0.1" so localhost and the tunnel are the only ways in.'
            )
        password_generated = share and password is None
        if password_generated:
            password = secrets.token_urlsafe(9)

        # Validation is done; building the client can still fail, before
        # anything that needs releasing exists.
        _client_autobuild.ensure_client_is_built()
        self.host = host
        self.password = password
        self.workspace_id = workspace_id
        self.verbose = verbose
        self.allow_embedding = allow_embedding
        self._stopped = False
        self._share_tunnel: CloudflaredTunnel | None = None
        self._connected_clients: dict[int, ClientHandle] = {}
        self._client_lock = threading.RLock()
        self._client_connect_cb: list[Callable[[ClientHandle], Any]] = []
        self._client_disconnect_cb: list[Callable[[ClientHandle], Any]] = []
        self._gui_order_counter = 0
        self._gui_order_lock = threading.Lock()
        self._plotly_lock = threading.Lock()
        self._plotly_runtime_queued = False
        self._thread_executor = ThreadPoolExecutor(max_workers=32)

        server = WebsockServer(
            host,
            port,
            on_connect=self._on_connect,
            on_disconnect=self._on_disconnect,
            index_html=Path(__file__).resolve().parent / "client" / "build" / "index.html",
            verbose=verbose,
            password=password,
            allowed_hosts=normalized_allowed_hosts,
            allow_embedding=allow_embedding,
        )
        self._websock_server = server
        self._event_loop = server._broadcast_buffer.event_loop
        server.register_handler(_messages.PageSubscribeMessage, self._handle_page_subscribe)
        server.register_handler(_messages.ClientPingMessage, self._handle_client_ping)
        server.register_handler(_messages.FileTransferAbort, self._handle_file_transfer_abort)

        try:
            # The workspace is complete before the server listens, so no
            # browser ever sees part of it.
            server.queue_message_or_raise(
                _messages.WorkspaceConfigurationMessage(workspace_id=workspace_id)
            )
            self.pages = Pages(self, default_page_name)
            self.panes = self.pages.default.panes
            self.gui = self.pages.default.gui
            server.start()
            self.port = server._port

            # A tunnel failure is reported but not fatal: the dashboard still
            # works locally.
            if share:
                tunnel = CloudflaredTunnel(self.port)
                try:
                    share_url = tunnel.start()
                except ShareTunnelError as error:
                    print(f"Leika share tunnel failed: {error}")
                else:
                    self._share_tunnel = tunnel
                    server.trust_proxy_host(cast(str, urlsplit(share_url).hostname))

            if verbose:
                print(f"Leika listening at {self.url}")
                if self.share_url is not None:
                    print(f"Leika share URL: {self.share_url}")
                if password_generated:
                    print(f"Leika password (auto-generated): {password}")
        except BaseException:
            # Release what construction started; its failure is the one reported.
            with contextlib.suppress(Exception):
                self._shut_down()
            raise

    def _client(self, client_id: int) -> ClientHandle | None:
        with self._client_lock:
            return self._connected_clients.get(client_id)

    async def _on_connect(self, conn: WebsockClientConnection) -> None:
        client = ClientHandle(conn, self)
        with self._client_lock:
            self._connected_clients[conn.client_id] = client
            callbacks = tuple(self._client_connect_cb)
        for callback in callbacks:
            await self._await_user_callback(callback, client)

    async def _on_disconnect(self, conn: WebsockClientConnection) -> None:
        with self._client_lock:
            client = self._connected_clients.pop(conn.client_id, None)
            callbacks = tuple(self._client_disconnect_cb)
        if client is None:
            return
        client.gui._retire_scope()
        for page in self.pages:
            page.gui._discard_client_work(conn.client_id)
        for callback in callbacks:
            await self._await_user_callback(callback, client)

    @property
    def share_url(self) -> str | None:
        """Public tunnel URL, or None when no tunnel is live."""
        tunnel = self._share_tunnel
        return None if tunnel is None else tunnel.url

    @property
    def url(self) -> str:
        """Browser URL for the server, showing a wildcard bind as ``localhost``."""
        host = cast(str, _canonical_hostname(self.host))
        try:
            wildcard = ipaddress.ip_address(host).is_unspecified
        except ValueError:
            wildcard = False
        if wildcard:
            host = "localhost"
        elif ":" in host and not host.startswith("["):
            host = f"[{host.replace('%', '%25')}]"
        return f"http://{host}:{self.port}"

    def _next_gui_order(self) -> float:
        """Allocate one deterministic implicit order across this server's GUIs."""
        with self._gui_order_lock:
            self._gui_order_counter += 1
            return self._gui_order_counter

    def _ensure_plotly_runtime(self) -> None:
        """Queue Plotly's browser runtime once; replay brings it to later browsers."""
        with self._plotly_lock:
            if self._plotly_runtime_queued:
                return
            try:
                import plotly
            except ImportError as error:
                raise ImportError(
                    "You must have the `plotly` package installed to use Plotly elements."
                ) from error
            runtime = Path(plotly.__file__ or "").parent / "package_data" / "plotly.min.js"
            self._websock_server.queue_message_or_raise(
                _messages.RunJavascriptMessage(source=runtime.read_text("utf-8"))
            )
            self._plotly_runtime_queued = True

    def _handle_file_transfer_abort(
        self, client_id: ClientId, message: _messages.FileTransferAbort
    ) -> None:
        client = self._client(client_id)
        if client is not None:
            client._cancel_outgoing_file_transfer(message.transfer_uuid)

    def _handle_page_subscribe(
        self, client_id: ClientId, message: _messages.PageSubscribeMessage
    ) -> None:
        """Replace one browser's private active-page stream."""
        if message.generation < 0:
            return
        with self.pages._lock:
            page = self.pages._page_from_page_id.get(message.page_id)
        client = self._client(client_id)
        if page is None or client is None:
            return
        with page.panes._lock:
            client._websock_connection.request_delivery_scope(
                message.page_id,
                _messages.PageStreamBeginMessage(
                    page_id=message.page_id, generation=message.generation
                ),
                _messages.PageStreamReadyMessage(
                    page_id=message.page_id, generation=message.generation
                ),
            )

    def _handle_client_ping(
        self, client_id: ClientId, message: _messages.ClientPingMessage
    ) -> None:
        """Answer one client's ping at once.

        Flushed, because the outgoing window would add a frame to every reading.
        """
        client = self._client(client_id)
        if client is None or not math.isfinite(message.sent_ms):
            return
        client._websock_connection.queue_message(
            _messages.ServerPongMessage(sent_ms=message.sent_ms)
        )
        client.flush()

    @property
    def clients(self) -> dict[int, ClientHandle]:
        """A copy of the connected clients, keyed by client ID."""
        with self._client_lock:
            return self._connected_clients.copy()

    def __enter__(self) -> Server:
        return self

    def __exit__(self, *_: Any) -> None:
        self.stop()

    def show(self, height: int = 600) -> Any:
        """Display inline in IPython, or else open the default browser.

        Inline display needs ``Server(allow_embedding=True)``.

        Args:
            height: Height in pixels of the inline frame.

        Returns:
            The IPython frame, or None when a browser was opened.
        """
        validate_positive_integer(height, "height")
        try:
            from IPython import get_ipython  # type: ignore[import-not-found]

            if get_ipython() is not None:
                if not self.allow_embedding:
                    raise RuntimeError(
                        "Inline display is disabled by frame protection; construct "
                        "Server(allow_embedding=True) to opt in."
                    )
                from IPython.display import IFrame, display  # type: ignore[import-not-found]

                frame = IFrame(self.url, width="100%", height=height)
                display(frame)
                return frame
        except ImportError:
            pass
        import webbrowser

        webbrowser.open(self.url)
        return None

    async def _await_user_callback(self, callback: Callable[..., Any], *args: Any) -> None:
        await await_user_callback(self._thread_executor, callback, *args)

    def _shut_down(self) -> None:
        """Stop serving, then close the tunnel and cancel callbacks not yet started."""
        if threading.current_thread() is self._websock_server._server_thread:
            # Waiting here would wait for this thread itself, and connection
            # teardown still needs the pool; finish from another thread.
            self._websock_server.signal_stop()
            threading.Thread(target=self._shut_down, name="leika-stop", daemon=True).start()
            return
        with self._client_lock:
            tunnel, self._share_tunnel = self._share_tunnel, None
        with contextlib.ExitStack() as cleanup:
            # Each step runs even if an earlier one fails.
            cleanup.callback(self._thread_executor.shutdown, wait=False, cancel_futures=True)
            if tunnel is not None:
                cleanup.callback(tunnel.close)
            self._websock_server.stop()

    def stop(self) -> None:
        """Stop the server, retire every GUI, and cancel callbacks not yet started.

        Running callbacks finish on their own threads. Safe to call from a
        callback, from the event loop, and more than once.
        """
        with self._client_lock:
            self._stopped = True
            clients = tuple(self._connected_clients.values())
        for client in clients:
            client.gui._retire_scope()
        for page in self.pages:
            page.gui._retire_scope()
        self._shut_down()

    def _add_client_callback(
        self, callbacks: list[Callable[[ClientHandle], Any]], cb: Callable[[ClientHandle], Any]
    ) -> tuple[ClientHandle, ...]:
        """Register a callback; return the clients connected at that moment."""
        if not callable(cb):
            raise TypeError("client callback must be callable")
        with self._client_lock:
            if self._stopped:
                raise RuntimeError("Cannot register callbacks after Server.stop().")
            callbacks.append(cb)
            return tuple(self._connected_clients.values())

    def on_client_connect(
        self, cb: Callable[[ClientHandle], NoneOrCoroutine]
    ) -> Callable[[ClientHandle], NoneOrCoroutine]:
        """Register a callback for each client that connects, including those
        already connected.

        Plain functions run in a thread pool; async functions run on the event
        loop, which avoids races between callbacks.

        Args:
            cb: Callback taking the :class:`ClientHandle`.

        Returns:
            ``cb``, so this works as a decorator.
        """
        clients = self._add_client_callback(self._client_connect_cb, cb)

        async def call_if_connected(client: ClientHandle) -> None:
            if self._client(client.client_id) is client:
                await self._await_user_callback(cb, client)

        for client in clients:
            asyncio.run_coroutine_threadsafe(
                call_if_connected(client), self._event_loop
            ).add_done_callback(print_async_errors)
        return cb

    def on_client_disconnect(
        self, cb: Callable[[ClientHandle], NoneOrCoroutine]
    ) -> Callable[[ClientHandle], NoneOrCoroutine]:
        """Register a callback for each client that disconnects.

        Plain functions run in a thread pool; async functions run on the event
        loop.

        Args:
            cb: Callback taking the :class:`ClientHandle`.

        Returns:
            ``cb``, so this works as a decorator.
        """
        self._add_client_callback(self._client_disconnect_cb, cb)
        return cb

    def flush(self) -> None:
        """Send pending broadcast messages now, without waiting for delivery."""
        self._websock_server.flush()

    def atomic(self) -> ContextManager[None]:
        """Hold outgoing messages until the outermost ``with`` block exits.

        Messages keep their order and then go out together, in as few windows as
        the transport allows. Browsers do not apply them as one transaction.
        """
        return self._websock_server.atomic()

    def register_http_asset(self, path: Path) -> str:
        """Serve a file over HTTP, behind the server's password.

        Browsers fetch heavy content, such as a document's images, faster this
        way than inside a message. The file is read once: later changes to it
        do not change the URL's content. Assets share a 128 MiB cache.

        Args:
            path: Regular file to serve.

        Returns:
            Its root-relative URL, ``/leika-assets/<hash><suffix>``, which
            browsers may cache forever.
        """
        if not isinstance(path, Path):
            raise TypeError("path must be a pathlib.Path")
        return self._websock_server.register_http_asset(path).url

    def _register_http_image(self, path: Path) -> HttpAsset:
        """:meth:`register_http_asset`, also returning the picture's size."""
        return self._websock_server.register_http_asset(path)

    def send_file_download(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int = 1024 * 1024,
        save_immediately: bool = False,
    ) -> None:
        """Send a file for every connected client to download.

        Args:
            filename: Name of the file, which also gives its MIME type.
            content: The bytes, or a path read once per client; see
                :meth:`ClientHandle.send_file_download`.
            chunk_size: Positive part size, at most 8 MiB.
            save_immediately: Save the file at once, rather than offer a link in
                a notification.
        """
        filename, content = validate_file_send(filename, content, chunk_size)
        if type(save_immediately) is not bool:
            raise TypeError("save_immediately must be a bool.")
        disposition = "save" if save_immediately else "link"
        for client in self.clients.values():
            client._send_download(filename, content, chunk_size, disposition)

    def send_file_preview(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int = 1024 * 1024,
        max_bytes: int = PREVIEW_MAX_BYTES,
    ) -> None:
        """Open a file in a dialog on every connected client.

        Args:
            filename: Name of the file, whose type picks the viewer.
            content: The bytes, or a path read once per client; see
                :meth:`ClientHandle.send_file_download`.
            chunk_size: Positive part size, at most 8 MiB.
            max_bytes: Size above which the file is not sent; see
                :meth:`ClientHandle.send_file_preview`.
        """
        filename, content = validate_file_send(filename, content, chunk_size)
        validate_nonnegative_integer(max_bytes, "max_bytes")
        for client in self.clients.values():
            client._send_preview(filename, content, chunk_size=chunk_size, max_bytes=max_bytes)

    def get_event_loop(self) -> asyncio.AbstractEventLoop:
        """The asyncio event loop of Leika's background thread."""
        return self._event_loop

    def sleep_forever(self) -> None:
        """Block the calling thread forever, keeping the server running."""
        while True:
            time.sleep(3600)
