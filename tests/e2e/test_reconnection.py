"""A lost transport must recover without navigating or refreshing the page."""

from __future__ import annotations

import select
import socket
import socketserver
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import numpy as np
import pytest
from playwright.sync_api import expect

import leika

from .utils import (
    CLIP,
    MARK,
    READY,
    RECORD_SOCKETS,
    RELEASE_FRAMES,
    VIDEOS,
    box,
    find_gui_input,
    find_gui_row,
    mark_name,
    open_leika,
    serve_scene,
    set_visibility,
    wait_until,
)


@contextmanager
def sleepable_link(port: int) -> Iterator[tuple[str, Callable[[], None]]]:
    """A URL relaying to `port`, and a function that cuts what it relays as a
    laptop's sleep does: the server's end closes, as the server's pings drop a
    peer that stopped answering, and the browser's end stays open but carries
    nothing, since that close never reached the sleeping laptop. Connections
    made afterwards relay normally."""
    stop = threading.Event()
    cuts: list[threading.Event] = []

    class Relay(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            cut = threading.Event()
            cuts.append(cut)
            with socket.create_connection(("127.0.0.1", port)) as remote:
                while not cut.is_set() and not stop.is_set():
                    readable, _, _ = select.select((self.request, remote), (), (), 0.05)
                    for source in readable:
                        data = source.recv(65536)
                        if not data:
                            return
                        (remote if source is self.request else self.request).sendall(data)
            stop.wait()

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

    def sleep() -> None:
        for cut in cuts:
            cut.set()

    with Server(("127.0.0.1", 0), Relay) as relay:
        thread = threading.Thread(target=relay.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{relay.server_address[1]}", sleep
        finally:
            stop.set()
            relay.shutdown()
            thread.join(2)


def return_to_view(page, server, background: bool) -> None:
    """A background tab holds its retries until it is visible again."""
    if background:
        page.wait_for_timeout(1_200)
        assert not server.clients
    set_visibility(page, "visible")
    expect(page.locator(MARK)).to_have_attribute(
        "aria-label", mark_name("Connected"), timeout=15_000
    )
    expect(page.locator(READY)).to_be_visible()


def set_slider(page, slider, label: str) -> None:
    control = find_gui_input(page, label)
    control.fill("0.8")
    control.press("Enter")
    wait_until(lambda: slider.value == 0.8)


@pytest.mark.parametrize("background", [False, True])
def test_server_restart_reconnects_when_visible_without_window_focus(
    leika_server, leika_page, background
):
    # A visible page can lack focus while the user is in browser chrome, an
    # embedded pane or another window; its retries must still run.
    leika_page.evaluate(
        """() => {
            window.reconnectPageMarker = 'same document';
            Object.defineProperty(document, "hasFocus", {configurable: true, value: () => false});
        }"""
    )
    set_visibility(leika_page, "hidden" if background else "visible")
    leika_server.stop()
    expect(leika_page.locator(MARK)).to_have_attribute(
        "aria-label", mark_name("Inactive" if background else "Connecting…"), timeout=15_000
    )
    with leika.Server(host="127.0.0.1", port=leika_server.port, verbose=False) as restarted:
        restarted.gui.add_slider("Restarted gain", 0.3, min=0.0, max=1.0, step=0.1)
        return_to_view(leika_page, restarted, background)
        expect(find_gui_input(leika_page, "Restarted gain")).to_have_value("0.3")
        assert leika_page.evaluate("() => window.reconnectPageMarker") == "same document"


def test_a_replaced_socket_cannot_disturb_its_successor(leika_server, page):
    page.add_init_script(RECORD_SOCKETS)
    slider = leika_server.gui.add_slider("Recovered gain", 0.5, min=0.0, max=1.0, step=0.1)
    open_leika(page, leika_server.url)
    page.evaluate(
        """() => {
            const socket = window.connectionTestSockets[0];
            window.staleSocketCallbacks = {close: socket.onclose, message: socket.onmessage};
            socket.close();
        }"""
    )
    # The mark still reads Connected until the close arrives: wait for its
    # successor instead.
    page.wait_for_function(
        "() => window.connectionTestSockets[1]?.readyState === WebSocket.OPEN", timeout=15_000
    )
    expect(page.locator(MARK)).to_have_attribute("aria-label", mark_name("Connected"))
    expect(page.locator(READY)).to_be_visible()
    page.evaluate(
        """() => {
            const stale = window.staleSocketCallbacks;
            stale.close(new CloseEvent("close", {code: 1002, reason: "Stale close"}));
            stale.message(new MessageEvent("message", {data: new ArrayBuffer(1)}));
        }"""
    )
    # Past another retry tick, a duplicate timer or a stale event would have
    # replaced the new socket.
    page.wait_for_timeout(1_200)
    expect(page.locator(MARK)).to_have_attribute("aria-label", mark_name("Connected"))
    assert page.evaluate("() => window.connectionTestSockets.length") == 2
    set_slider(page, slider, "Recovered gain")


@pytest.mark.parametrize("lid_closed", [False, True])
def test_a_connection_that_died_while_the_machine_slept_is_replaced_on_waking(
    leika_server, page, lid_closed
):
    """A sleeping laptop misses the server's close, so on waking its socket
    looks open but carries nothing. The page replaces it at once, or once it
    shows again if the closed lid hid it, rather than wait for a reload."""
    server = leika_server
    slider = server.gui.add_slider("Gain", 0.5, min=0.0, max=1.0, step=0.1)
    # The page's clock, so the sleep can pass in an instant.
    page.clock.install()
    with sleepable_link(server.port) as (url, sleep):
        open_leika(page, url)
        if lid_closed:
            set_visibility(page, "hidden")
        sleep()
        wait_until(lambda: not server.clients)
        slider.value = 0.2
        # Timers fire once, overdue, as on waking.
        page.clock.fast_forward("05:00")
        if lid_closed:
            # The dead socket goes at once; its successor waits for the page
            # to show.
            expect(page.locator(MARK)).to_have_attribute("aria-label", mark_name("Inactive"))
            set_visibility(page, "visible")
        expect(find_gui_input(page, "Gain")).to_have_value("0.2")
        expect(page.locator(MARK)).to_have_attribute("aria-label", mark_name("Connected"))
        expect(page.locator(READY)).to_be_visible()
        assert len(server.clients) == 1
        set_slider(page, slider, "Gain")


@pytest.mark.parametrize("phone", [False, True])
def test_a_reconnect_keeps_the_controls_and_pages_inert_until_the_new_ones_have_all_arrived(
    leika_server, page, phone
):
    """The previous connection's controls and pages stay on screen, inert,
    while the new connection replays, then give way to its controls in one
    step, so the panel neither empties and refills nor, on a phone, folds."""
    server = leika_server
    slider = server.gui.add_slider("Gain", 0.5, min=0.0, max=1.0, step=0.1)
    removed = server.gui.add_checkbox("Removed", initial_value=True)
    server.pages.add("Notes", page_id="notes")
    if phone:
        page.set_viewport_size({"width": 420, "height": 700})
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, server.url)
    gui = page.locator("[data-leika-generated-gui]")
    find_gui_row(page, "Gain").evaluate("row => { window.keptRow = row; }")
    sheet = page.locator("[data-leika-bottom-panel]")
    height = box(sheet)["height"] if phone else None

    # Dropped while hidden, the page waits to reconnect until it is shown.
    set_visibility(page, "hidden")
    page.evaluate("() => window.connectionTestSockets.at(-1).close()")
    wait_until(lambda: not server.clients)
    removed.remove()
    server.gui.add_checkbox("Added", initial_value=True)
    # Holding what the page receives keeps the replay from completing.
    page.evaluate("() => { window.heldFrames = []; }")
    set_visibility(page, "visible")
    page.wait_for_function("() => window.heldFrames.length > 0")
    wait_until(lambda: len(server.clients) == 1)
    page.wait_for_timeout(300)
    expect(gui.get_by_text("Removed", exact=True)).to_be_visible()
    expect(gui.get_by_text("Added", exact=True)).to_have_count(0)
    expect(gui.locator("[inert]:not([hidden])")).to_have_count(1)
    expect(page.locator("[data-leika-page-menu]")).to_be_visible()
    if phone:
        assert box(sheet)["height"] == height

    page.evaluate(RELEASE_FRAMES)
    expect(page.locator(READY)).to_be_visible()
    expect(gui.get_by_text("Added", exact=True)).to_be_visible()
    expect(gui.get_by_text("Removed", exact=True)).to_have_count(0)
    expect(gui.locator("[inert]")).to_have_count(0)
    # The same server's controls are the same controls, never remounted.
    assert find_gui_row(page, "Gain").evaluate("row => row === window.keptRow")
    set_slider(page, slider, "Gain")


def test_a_reconnect_keeps_a_gui_image_sent_again_without_decoding_it_again(leika_server, page):
    """An image the new connection sends again, unchanged, keeps its object
    URL and element, so the browser decodes nothing."""
    server = leika_server
    server.gui.add_image(np.full((8, 8, 3), 200, np.uint8), label="Preview")
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, server.url)
    image = page.locator("[data-leika-generated-gui] img")
    expect(image).to_be_visible()
    image.evaluate("img => { window.keptImage = img; window.keptSrc = img.src; }")

    # Hidden, the page waits to reconnect until it is shown.
    set_visibility(page, "hidden")
    page.evaluate("() => window.connectionTestSockets.at(-1).close()")
    wait_until(lambda: not server.clients)
    server.gui.add_checkbox("Added", initial_value=True)
    set_visibility(page, "visible")
    expect(page.get_by_role("checkbox", name="Added")).to_be_visible(timeout=15_000)
    assert image.evaluate("img => img === window.keptImage && img.src === window.keptSrc")


def test_a_reconnect_keeps_a_modal_inert_and_shows_it_open_while_python_keeps_it(
    leika_server, page
):
    """A modal of the held GUI takes no edit and no dismissal, which would
    reach no Python, and one Python still has open shows open once the new
    connection's GUI replaces it."""
    server = leika_server
    with server.gui.add_modal("Kept modal"):
        checkbox = server.gui.add_checkbox("Modal box", initial_value=True)
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, server.url)
    dialog = page.locator('[data-slot="dialog-content"]')
    field = dialog.locator('[role="checkbox"]')
    expect(field).to_have_attribute("aria-checked", "true")

    page.evaluate("() => { window.heldFrames = []; window.connectionTestSockets.at(-1).close(); }")
    page.wait_for_function("() => window.heldFrames.length > 0")
    wait_until(lambda: len(server.clients) == 1)
    expect(dialog).to_have_attribute("inert", "")
    field.click(force=True)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    expect(dialog).to_be_visible()
    expect(field).to_have_attribute("aria-checked", "true")

    page.evaluate(RELEASE_FRAMES)
    expect(page.locator(READY)).to_be_visible()
    expect(dialog).to_be_visible()
    expect(dialog).not_to_have_attribute("inert", "")
    expect(field).to_have_attribute("aria-checked", "true")
    assert checkbox.value is True
    field.click()
    expect(field).to_have_attribute("aria-checked", "false")
    wait_until(lambda: checkbox.value is False)


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.parametrize("grouped", [False, True])
def test_reconnect_preserves_renderers_and_reconciles_content(
    leika_server, page, background, grouped
):
    server = leika_server
    group = "episode" if grouped else None
    if grouped:
        server.gui.add_video_controls(sync_group=group)
    video_pane = server.panes.add_video(
        CLIP, pane_id="video", title="Task", sync_group=group, fps=10
    )
    removed = server.panes.add_video(CLIP, pane_id="removed", sync_group=group, fps=10)
    scene = server.panes.add_viser(serve_scene(page, server.url + "/scene"), pane_id="scene")
    slider = server.gui.add_slider("Gain", 0.5, min=0.0, max=1.0, step=0.1)
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, server.url)
    video = page.locator('[data-viewport-pane="video"] video')
    expect(video).to_have_count(1)
    # Pausing the element reaches its clock only once the clock has started
    # it: a group starts once every member has loaded.
    page.wait_for_function(f"{VIDEOS}.every(v => !v.paused)")
    video.evaluate("""v => {
        window.keptVideo = v; window.keptFrame = document.querySelector('iframe');
    }""")
    # A group's panel row is unlabeled; a lone video's bar names its pane.
    subject = "" if grouped else " Task"
    # The viewer pauses on frame 8 and sets a speed through the controls.
    page.get_by_role("button", name=f"Pause{subject}", exact=True).click()
    seek = page.get_by_role("slider", name=f"Seek{subject}", exact=True)
    seek.focus()
    seek.press("Home")
    for _ in range(8):
        seek.press("ArrowRight")
    speed = "Playback speed" if grouped else "Task playback speed"
    page.get_by_role("combobox", name=speed, exact=True).click()
    page.get_by_role("option", name="1.5×", exact=True).click()
    page.wait_for_function(
        """v => v.paused && !v.seeking && Math.floor(v.currentTime * 10) === 8
          && v.playbackRate === 1.5""",
        arg=video.element_handle(),
    )
    page.get_by_role("button", name=f"Loop{subject}", exact=True).click()
    frame = page.locator("iframe").element_handle().content_frame()
    frame.evaluate("window.reconnectMarker = 'kept'")
    old_clients = set(server.clients)

    # Close the real socket while hidden; retries wait until the tab returns.
    set_visibility(page, "hidden")
    page.evaluate(
        "() => window.connectionTestSockets.at(-1).close(1000, 'Test socket interruption')"
    )
    expect(page.locator(MARK)).to_have_attribute(
        "aria-label", mark_name("Inactive"), timeout=10_000
    )
    assert video.evaluate("v => v === window.keptVideo")
    assert page.evaluate("window.keptFrame === document.querySelector('iframe')")
    removed.remove()
    video_pane.title = "Replayed video"
    return_to_view(page, server, background)
    expect(page.locator("video")).to_have_count(1)
    expect(video).to_have_attribute("aria-label", "Replayed video")
    kept, paused, time, rate = video.evaluate(
        "v => [v === window.keptVideo, v.paused, v.currentTime, v.playbackRate]"
    )
    assert kept and paused and abs(time - 0.8) < 0.1 and rate == 1.5, (kept, paused, time, rate)
    assert page.evaluate("window.keptFrame === document.querySelector('iframe')")
    assert frame.evaluate("window.reconnectMarker") == "kept"
    subject = "" if grouped else " Replayed video"
    expect(page.get_by_role("button", name=f"Loop{subject}", exact=True)).to_have_attribute(
        "aria-pressed", "false"
    )
    page.get_by_role("button", name=f"Next frame{subject}", exact=True).click()
    page.wait_for_function('Math.floor(document.querySelector("video").currentTime * 10) === 9')
    wait_until(lambda: len(server.clients) == 1 and not old_clients & set(server.clients))
    # The new connection is told which page shows.
    wait_until(lambda: video_pane.has_viewers)
    set_slider(page, slider, "Gain")
    scene.update(server.url + "/changed-scene")
    page.wait_for_function("window.keptFrame !== document.querySelector('iframe')")
