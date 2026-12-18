"""The server: workspace, connected clients and lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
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
from ._client_handle import ClientHandle, send_downloads, send_previews
from ._file_transfer import PREVIEW_MAX_BYTES
from ._gui_api import GuiApi
from ._pages import Pages, _page_name_from_label
from ._panes import Panes
from ._plotly import plotly_theme_templates
from ._share import CloudflaredTunnel, ShareTunnelError
from ._transport._auth import HttpPasswordGuard
from ._transport._http_security import (
    _canonical_hostname,
    _configured_allowed_hosts,
    _ip,
    _is_loopback_host,
    url_host,
)
from ._transport._websocket import ClientId, WebsockClientConnection, WebsockServer
from ._validation import (
    StrictAttributes,
    validate_bool,
    validate_layout_id,
    validate_positive_integer,
)

NoneOrCoroutine = TypeVar("NoneOrCoroutine", None, Coroutine)


class Server(StrictAttributes):
    """A Leika workspace, served to browsers over HTTP and a websocket.

    Each connection sends its next batch once the browser has received the
    last, so updates to a slow browser coalesce into fewer, newer frames.

    Args:
        host: Interface to bind. A wildcard bind accepts localhost and IP-literal
            request hosts; ``allowed_hosts`` adds other names.
        port: First port to try; occupied ports are skipped, and 0 lets the OS
            choose. ``port`` and :attr:`url` report the bound port.
        workspace_id: Identity under which browsers save their layouts.
        label: Name of the default page; "Main" when None or empty.
        password: Password, entered on a login page, that guards every request
            and the websocket.
        allowed_hosts: Extra request host names, without ports, to accept. None
            reads the JSON array in ``$XDG_CONFIG_HOME/leika/allowed_hosts.json``
            (``~/.config`` by default), if present; a sequence replaces it, so
            ``[]`` disables it.
        allow_embedding: Allow the page in frames, such as :meth:`show` in a
            notebook.
        share: Also open a Cloudflare quick tunnel at :attr:`share_url`. Needs
            ``cloudflared`` on the PATH and a loopback ``host``, and always uses
            a password, generating one if none is given. If the tunnel fails,
            the server prints why and runs without it.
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
            validate_bool(flag, name)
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
        self._host = host
        self._password = password
        self._workspace_id = workspace_id
        self._verbose = verbose
        self._allow_embedding = allow_embedding
        self._stopped = False
        self._share_tunnel: CloudflaredTunnel | None = None
        self._connected_clients: dict[int, ClientHandle] = {}
        self._client_lock = threading.RLock()
        self._client_connect_cb: list[Callable[[ClientHandle], Any]] = []
        self._client_disconnect_cb: list[Callable[[ClientHandle], Any]] = []
        self._gui_orders = itertools.count(1)
        """Implicit GUI orders, shared by every page's and client's GUI."""
        self._plotly_lock = threading.Lock()
        self._plotly_runtime_queued = False
        self._thread_executor = ThreadPoolExecutor(max_workers=32)

        server = WebsockServer(
            host,
            port,
            on_connect=self._on_connect,
            on_disconnect=self._on_disconnect,
            index_html=Path(__file__).resolve().parent / "client" / "build" / "index.html",
            # So the first paint has the workspace's saved panel arrangement,
            # its configured placement and its theme.
            page_message_types=(
                _messages.WorkspaceConfigurationMessage,
                _messages.ThemeConfigurationMessage,
            ),
            verbose=verbose,
            password=password,
            allowed_hosts=normalized_allowed_hosts,
            allow_embedding=allow_embedding,
        )
        self._websock_server = server
        self._event_loop = server._broadcast_buffer.event_loop
        server.register_handler(_messages.PageViewMessage, self._handle_page_view)
        server.register_handler(_messages.ClientPingMessage, self._handle_client_ping)
        server.register_handler(_messages.FileTransferAbort, self._handle_file_transfer_abort)

        try:
            # The workspace is complete before the server listens, so no
            # browser ever sees part of it.
            server.queue_message_or_raise(
                _messages.WorkspaceConfigurationMessage(workspace_id=workspace_id)
            )
            self._pages = Pages(self, default_page_name)
            server.start()
            self._port = server._port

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
            await await_user_callback(self._thread_executor, callback, client)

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
            await await_user_callback(self._thread_executor, callback, client)

    @property
    def host(self) -> str:
        """Interface the server binds."""
        return self._host

    @property
    def port(self) -> int:
        """Port the server listens on."""
        return self._port

    @property
    def password(self) -> str | None:
        """Password guarding every request, or None."""
        return self._password

    @property
    def workspace_id(self) -> str:
        """Identity under which browsers save their layouts."""
        return self._workspace_id

    @property
    def verbose(self) -> bool:
        """Whether the server prints its URLs and connections."""
        return self._verbose

    @property
    def allow_embedding(self) -> bool:
        """Whether the page may be shown in frames."""
        return self._allow_embedding

    @property
    def pages(self) -> Pages:
        """The workspace's pages; :meth:`Pages.add` adds one."""
        return self._pages

    @property
    def panes(self) -> Panes:
        """The default page's panes."""
        return self._pages.default.panes

    @property
    def gui(self) -> GuiApi:
        """The default page's control panel and commands."""
        return self._pages.default.gui

    @property
    def share_url(self) -> str | None:
        """Public tunnel URL, or None when no tunnel is live."""
        tunnel = self._share_tunnel
        return None if tunnel is None else tunnel.url

    @property
    def url(self) -> str:
        """Browser URL for the server, showing a wildcard bind as ``localhost``."""
        host = cast(str, _canonical_hostname(self.host))
        address = _ip(host)
        if address is not None and address.is_unspecified:
            host = "localhost"
        return f"http://{url_host(host)}:{self.port}"

    def _ensure_plotly_runtime(self) -> None:
        """Serve Plotly's browser runtime and queue its URL, with the viewer's
        themes, once; replay brings them to later browsers, each of which loads
        the runtime when it first draws a plot."""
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
            asset = self._websock_server.register_http_asset(runtime, pinned=True)
            self._websock_server.queue_message_or_raise(
                _messages.PlotlyRuntimeMessage(
                    url=asset.url, theme_templates=plotly_theme_templates()
                )
            )
            self._plotly_runtime_queued = True

    def _handle_file_transfer_abort(
        self, client_id: ClientId, message: _messages.FileTransferAbort
    ) -> None:
        client = self._client(client_id)
        if client is not None:
            client._cancel_outgoing_file_transfer(message.transfer_uuid)

    def _handle_page_view(self, client_id: ClientId, message: _messages.PageViewMessage) -> None:
        """Record the page one browser shows; its deferred pane updates go at once."""
        client = self._client(client_id)
        if client is not None:
            client._websock_connection.view_page(message.page_id)

    def _handle_client_ping(
        self, client_id: ClientId, message: _messages.ClientPingMessage
    ) -> None:
        """Answer one client's ping, flushed: the outgoing window would add a
        frame to every reading."""
        client = self._client(client_id)
        if client is None:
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
        """Display inline in IPython, which needs ``Server(allow_embedding=True)``,
        and return the frame; otherwise open the default browser and return None.

        Args:
            height: Height in pixels of the inline frame.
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

        Running callbacks finish on their own threads. A viewer that has stopped
        answering, such as one behind a dropped tunnel, is cut off after about a
        second. Safe to call from a callback, from the event loop, and more than
        once; leaving a ``with`` block calls it.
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
        already connected; usable as a decorator.

        Plain functions run in a thread pool; async functions run on the event
        loop, which avoids races between callbacks.

        Args:
            cb: Callback taking the :class:`ClientHandle`.
        """
        clients = self._add_client_callback(self._client_connect_cb, cb)

        async def call_if_connected(client: ClientHandle) -> None:
            if self._client(client.client_id) is client:
                await await_user_callback(self._thread_executor, cb, client)

        for client in clients:
            asyncio.run_coroutine_threadsafe(
                call_if_connected(client), self._event_loop
            ).add_done_callback(print_async_errors)
        return cb

    def on_client_disconnect(
        self, cb: Callable[[ClientHandle], NoneOrCoroutine]
    ) -> Callable[[ClientHandle], NoneOrCoroutine]:
        """Register a callback for each client that disconnects, run as
        :meth:`on_client_connect` runs its callbacks; usable as a decorator.

        Args:
            cb: Callback taking the :class:`ClientHandle`.
        """
        self._add_client_callback(self._client_disconnect_cb, cb)
        return cb

    def flush(self) -> None:
        """Send pending broadcast messages now, without waiting for delivery."""
        self._websock_server.flush()

    def atomic(self) -> ContextManager[None]:
        """Hold outgoing messages until the outermost ``with`` block exits, then
        send them in order, in as few batches as the transport allows.

        Browsers do not apply them as one transaction.
        """
        return self._websock_server.atomic()

    def register_http_asset(self, path: Path) -> str:
        """Read a file once and serve it over HTTP, behind the server's password,
        at the returned root-relative URL, ``/leika-assets/<hash><suffix>``.

        Browsers fetch heavy content, such as a document's images, faster this
        way than inside a message, and cache it for good unless the server has a
        password. Markdown, in panel text and file previews, and video panes
        resolve the URL against the server's root, which may sit under a path
        prefix; HTML from :meth:`GuiApi.add_html` uses it as written. Assets
        share a 128 MiB cache that evicts the oldest first, and an evicted URL
        answers 404.

        Args:
            path: Regular file to serve, at most 64 MiB.
        """
        if not isinstance(path, Path):
            raise TypeError("path must be a pathlib.Path")
        return self._websock_server.register_http_asset(path).url

    def send_file_download(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int = 1024 * 1024,
        save_immediately: bool = False,
    ) -> None:
        """Send a file for every connected client to download, as
        :meth:`ClientHandle.send_file_download` does; a path is read once per client."""
        send_downloads(self.clients.values(), filename, content, chunk_size, save_immediately)

    def send_file_preview(
        self,
        filename: str,
        content: bytes | Path,
        chunk_size: int = 1024 * 1024,
        max_bytes: int = PREVIEW_MAX_BYTES,
    ) -> None:
        """Open a file in a dialog on every connected client, as
        :meth:`ClientHandle.send_file_preview` does; a path is read once per client."""
        send_previews(self.clients.values(), filename, content, chunk_size, max_bytes)

    def get_event_loop(self) -> asyncio.AbstractEventLoop:
        """The asyncio event loop of Leika's background thread."""
        return self._event_loop

    def sleep_forever(self) -> None:
        """Block the calling thread, keeping the server running, until Ctrl+C."""
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
