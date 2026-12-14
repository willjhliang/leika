"""End-to-end tests of a server behind a path prefix, as JupyterHub's proxy
serves one, and of a page told with `?websocket=` to connect to it there."""

from __future__ import annotations

import select
import socket
import socketserver
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit

import pytest
from PIL import Image
from playwright.sync_api import Page, expect

import leika

from .utils import CLIP, open_leika

PREFIX = "/user/lab/proxy/8080/"


@contextmanager
def _mount(server: leika.Server, mounts: dict[str, tuple[str, ...]]) -> Iterator[str]:
    """Proxy `server` as a host at its own origin does, and yield that origin:
    a request under one of `mounts`' prefixes, whose rest starts with one of
    that mount's strings, reaches the server's root, sockets included, and
    every other request gets a 404, so no URL that misses the prefix reaches
    the server. The server answers one request per connection."""
    port = urlsplit(server.url).port

    class Proxy(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            head = b""
            while b"\r\n" not in head:
                if not (data := self.request.recv(65536)):
                    return
                head += data
            method, target, request = head.split(b" ", 2)
            path = target.decode()
            for prefix, allowed in mounts.items():
                # A socket's address names the prefix without its last slash.
                rest = path[len(prefix) :]
                if f"{path}/".startswith(prefix) and rest.startswith(allowed):
                    break
            else:
                self.request.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                return
            with socket.create_connection(("127.0.0.1", port)) as remote:
                remote.sendall(b" ".join([method, f"/{rest}".encode(), request]))
                while True:
                    readable, _, _ = select.select((self.request, remote), (), ())
                    for source in readable:
                        if not (data := source.recv(65536)):
                            return
                        (remote if source is self.request else self.request).sendall(data)

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

    with Server(("127.0.0.1", 0), Proxy) as proxy:
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{proxy.server_address[1]}"
        finally:
            proxy.shutdown()


@pytest.mark.parametrize("override", [False, True], ids=["prefix", "websocket-override"])
def test_the_servers_files_load_from_its_root_under_a_prefix(
    leika_server: leika.Server, page: Page, tmp_path, override: bool
) -> None:
    """Markdown images and links, a streamed preview's figure and a video all
    load from the server's root, also when the page itself is served from
    elsewhere and names the server with `?websocket=`."""
    Image.new("RGB", (8, 6), "red").save(tmp_path / "dot.png")
    data = tmp_path / "data.csv"
    data.write_text("x\n1\n")
    data_url = leika_server.register_http_asset(data)
    leika_server.gui.add_text(
        None,
        f"![Dot](dot.png) [Data]({data_url})",
        editable=False,
        markdown=True,
        image_root=tmp_path,
    )
    # Past the first screen, which the page parses: the Markdown worker
    # parses the figure.
    report = tmp_path / "report.md"
    report.write_text("# Report\n\n" + "A readable paragraph.\n\n" * 600 + "![Late](dot.png)\n")
    leika_server.gui.add_preview_button("Read report", report)
    leika_server.panes.add_video(CLIP, pane_id="clip", title="Clip")

    # The page and its own files can come from another path, which serves
    # nothing else.
    mounts = {"/viewer/": ("?", "assets/"), PREFIX: ("",)} if override else {PREFIX: ("",)}
    with _mount(leika_server, mounts) as origin:
        root = origin + PREFIX
        if override:
            websocket = root.replace("http", "ws", 1).rstrip("/")
            open_leika(page, f"{origin}/viewer/?websocket={websocket}")
        else:
            open_leika(page, root)

        expect(page.get_by_role("img", name="Dot")).to_have_js_property("naturalWidth", 8)
        link = page.get_by_role("link", name="Data")
        expect(link).to_have_attribute("href", root + data_url[1:])
        page.wait_for_function("() => document.querySelector('video')?.readyState >= 1")
        page.get_by_role("button", name="Read report", exact=True).click()
        figure = page.get_by_role("dialog").get_by_role("img", name="Late")
        figure.scroll_into_view_if_needed()
        expect(figure).to_have_js_property("naturalWidth", 8)
