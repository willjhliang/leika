"""End-to-end tests of a server behind a path prefix, as JupyterHub's proxy
serves one, and of a page told with `?websocket=` to connect to it there."""

from __future__ import annotations

import pytest
from PIL import Image
from playwright.sync_api import Page, Route, expect

import leika

from .utils import CLIP, open_leika

PREFIX = "/user/lab/proxy/8080/"


def _mount(page: Page, server: leika.Server, mounts: dict[str, tuple[str, ...]]) -> None:
    """Proxy `server` as a host at its own origin would: a request under one of
    `mounts`' prefixes, whose rest starts with one of that mount's strings,
    reaches the server's root, and every other request fails, so no URL that
    misses the prefix reaches the server."""

    def forward(route: Route) -> None:
        path = route.request.url.removeprefix(server.url)
        for prefix, allowed in mounts.items():
            if path.startswith(prefix) and path[len(prefix) :].startswith(allowed):
                route.continue_(url=f"{server.url}/{path[len(prefix) :]}")
                return
        route.fulfill(status=404)

    page.route(f"{server.url}/**", forward)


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

    root = leika_server.url + PREFIX
    if override:
        # The page and its own files come from another path, which serves
        # nothing else.
        _mount(page, leika_server, {"/viewer/": ("?", "assets/"), PREFIX: ("",)})
        websocket = root.replace("http", "ws", 1).rstrip("/")
        open_leika(page, f"{leika_server.url}/viewer/?websocket={websocket}")
    else:
        _mount(page, leika_server, {PREFIX: ("",)})
        open_leika(page, root)

    expect(page.get_by_role("img", name="Dot")).to_have_js_property("naturalWidth", 8)
    expect(page.get_by_role("link", name="Data")).to_have_attribute("href", root + data_url[1:])
    page.wait_for_function("() => document.querySelector('video')?.readyState >= 1")
    page.get_by_role("button", name="Read report", exact=True).click()
    figure = page.get_by_role("dialog").get_by_role("img", name="Late")
    figure.scroll_into_view_if_needed()
    expect(figure).to_have_js_property("naturalWidth", 8)
