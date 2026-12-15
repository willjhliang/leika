from __future__ import annotations

import asyncio
import threading
from contextlib import ExitStack
from types import SimpleNamespace

import numpy as np
from playwright.sync_api import Route, expect

import leika

from .utils import find_free_port, require_webgl, serve_scene, wait_for_scheme, wait_until


def test_viser_pane_renders_an_iframe_and_repoints(leika_page, leika_server):
    # The pane points at a stand-in scene, so no viser is needed.
    scene = "http://scene.test"
    serve_scene(leika_page, scene + "/")
    with leika_page.expect_request(
        lambda request: request.is_navigation_request() and request.frame.parent_frame is not None
    ) as navigation:
        handle = leika_server.panes.add_viser(scene, pane_id="viser", title="Scene")
    assert navigation.value.header_value("referer") is None
    pane = leika_page.locator('[data-viewport-pane="viser"]')
    expect(pane).to_be_visible()
    expect(leika_page.locator('[data-viewport-pane-title="viser"]')).to_have_text("Scene")
    iframe = leika_page.locator('[data-viewport-pane-content="viser"] iframe')
    expect(iframe).to_have_count(1)
    # The origin gains a trailing slash, and the light theme adds no darkMode.
    expect(iframe).to_have_attribute("src", f"{scene}/")
    # Hiding the pane keeps the frame's document.
    frame = navigation.value.frame
    frame.wait_for_load_state()
    frame.evaluate("window.sceneMarker = document")
    handle.visible = False
    expect(iframe).not_to_be_visible()
    handle.visible = True
    expect(iframe).to_be_visible()
    assert frame.evaluate("window.sceneMarker === document")
    # Each new frame shows the pane's loading overlay until its own load, even
    # one back at the address an earlier frame loaded. Holding the frames'
    # requests keeps them loading.
    loading = pane.locator("[data-viewport-pane-loading]", has_text="Loading Viser…")
    expect(loading).to_have_count(0)
    held: list[Route] = []

    def hold(route: Route) -> None:
        if route.request.frame.parent_frame is None:
            route.continue_()
        else:
            held.append(route)

    leika_page.route("**/*", hold)
    handle.update(f"{leika_server.url}/other")
    expect(iframe).to_have_attribute("src", f"{leika_server.url}/other")
    expect(loading).to_be_visible()
    handle.update(leika_server.url)
    expect(iframe).to_have_attribute("src", f"{leika_server.url}/")
    expect(loading).to_be_visible()
    # Release the current frame; the replaced one's request went with it.
    held[-1].continue_()
    leika_page.unroute("**/*", hold)
    expect(loading).to_have_count(0)
    handle.update(f"{leika_server.url}/other")
    expect(iframe).to_have_attribute("src", f"{leika_server.url}/other")
    # A server target is proxied through Leika's own origin.
    handle.update(SimpleNamespace(get_port=lambda: 9876, get_host=lambda: "0.0.0.0"))
    expect(iframe).to_have_attribute("src", leika_server.url + handle.url)
    handle.remove()
    expect(pane).to_have_count(0)


def test_a_theme_flip_keeps_a_viser_scene_and_the_next_scene_loads_in_the_new_theme(
    leika_page, leika_server
):
    """Viser reads its theme from its URL once, as it starts, so a scene keeps
    the theme it loaded in rather than reloading; the next scene loads in the
    current one."""
    scene = serve_scene(leika_page, "http://scene.test/")
    handle = leika_server.panes.add_viser(scene, pane_id="viser", title="Scene")
    iframe = leika_page.locator('iframe[title="Scene"]')
    expect(iframe).to_have_attribute("src", scene)
    frame = iframe.element_handle().content_frame()
    assert frame is not None
    frame.wait_for_load_state()
    frame.evaluate("window.sceneMarker = document")

    leika_page.emulate_media(color_scheme="dark")
    wait_for_scheme(leika_page, "dark")
    leika_page.wait_for_timeout(300)
    expect(iframe).to_have_attribute("src", scene)
    assert frame.evaluate("window.sceneMarker === document")

    other = serve_scene(leika_page, "http://scene.test/other")
    handle.update(other)
    expect(iframe).to_have_attribute("src", f"{other}?darkMode=")


def test_password_protects_native_viser_embedding(page):
    require_webgl(page)
    import viser

    scene = viser.ViserServer(host="127.0.0.1", port=find_free_port())
    clicked = threading.Event()
    scene.gui.add_button("Core proxy check").on_click(lambda event: clicked.set())
    scene.scene.add_box("/box", color=(200, 80, 20), dimensions=(0.1, 0.1, 0.1))
    sockets = []
    page.on("websocket", lambda socket: sockets.append(socket.url))
    try:
        with leika.Server(
            host="127.0.0.1", port=0, password="test-password", verbose=False
        ) as server:
            pane = server.panes.add_viser(scene, minimize_gui=False)
            assert page.request.get(server.url + pane.url).status == 401
            page.goto(server.url)
            password = page.locator("input[type=password]")
            password.fill("test-password")
            password.press("Enter")
            frame = page.frame_locator("iframe")
            frame.get_by_role("button", name="Core proxy check", exact=True).click(timeout=30000)
            assert clicked.wait(5)
            assert any(pane.url.rstrip("/") in socket for socket in sockets)
            assert all(socket.startswith(server.url.replace("http:", "ws:")) for socket in sockets)
    finally:
        scene.stop()


def test_eight_live_scenes_update_from_leika_and_reconnect(page):
    require_webgl(page)
    import viser

    sockets = []
    page.on(
        "websocket",
        lambda socket: sockets.append(socket.url) if "/_leika/viser/" in socket.url else None,
    )

    def scene_frame(index):
        return page.frame_locator(f'iframe[title="Scene {index}"]')

    def expect_step(step):
        # Each scene's GUI shows its state as text, so the browser shows what
        # every Viser server sent it.
        for index in range(8):
            status = scene_frame(index).get_by_text(f"Scene {index} step {step}", exact=True)
            expect(status).to_be_visible(timeout=30_000)

    page.set_viewport_size({"width": 1600, "height": 1000})
    with ExitStack() as lifetime:
        server = lifetime.enter_context(leika.Server(host="127.0.0.1", port=0, verbose=False))
        scenes, statuses = [], []
        for index in range(8):
            scene = viser.ViserServer(host="127.0.0.1", port=find_free_port())
            lifetime.callback(scene.stop)
            scenes.append(scene)
            scene.scene.add_mesh_simple(
                f"/scene-{index}",
                vertices=np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32),
                faces=np.array([[0, 1, 2]], dtype=np.uint32),
                color=(200, 80, 20),
            )
            statuses.append(scene.gui.add_markdown(f"Scene {index} step 0"))
            server.panes.add_viser(
                scene, pane_id=f"scene-{index}", title=f"Scene {index}", minimize_gui=False
            )
        steps = iter(range(1, 3))

        def step(_):
            current = next(steps)
            for index, status in enumerate(statuses):
                status.content = f"Scene {index} step {current}"

        server.gui.add_button("Step all scenes").on_click(step)
        page.goto(server.url)
        expect(page.locator("iframe")).to_have_count(8)
        wait_until(lambda: all(scene.get_clients() for scene in scenes), timeout=30)
        for index in range(8):
            expect(scene_frame(index).locator("canvas[data-engine]")).to_be_visible()
        expect_step(0)
        page.get_by_role("button", name="Step all scenes", exact=True).click()
        expect_step(1)
        old_clients = [set(scene.get_clients()) for scene in scenes]
        bodies = [scene_frame(index).locator("body") for index in range(8)]
        for body in bodies:
            body.evaluate("() => { window.sceneDocument = document }")
        proxy = server._websock_server._viser_proxy

        async def disconnect():
            await asyncio.gather(
                *(
                    connection.close(1012, "test reconnect")
                    for endpoint in proxy._endpoints.values()
                    for connection in tuple(endpoint.connections)
                )
            )

        asyncio.run_coroutine_threadsafe(disconnect(), proxy._loop).result(timeout=10)
        # Viser retries only while its document has focus, so focus each
        # embedded document in turn.
        for index, (scene, old) in enumerate(zip(scenes, old_clients)):
            page.locator(f'iframe[title="Scene {index}"]').focus()
            wait_until(lambda: bool(set(scene.get_clients()) - old), timeout=30)
        page.get_by_role("button", name="Step all scenes", exact=True).click()
        expect_step(2)
        assert all(body.evaluate("() => window.sceneDocument === document") for body in bodies)
        assert len(sockets) >= 16
        assert all(url.startswith(server.url.replace("http:", "ws:")) for url in sockets)
        # Close the page while its scenes still run, so stopping them cannot
        # raise errors in frames nobody watches.
        page.close()
