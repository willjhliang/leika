"""A lost transport must recover without navigating or refreshing the page."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

import leika

from .utils import (
    CLIP,
    MARK,
    READY,
    box,
    find_gui_input,
    find_gui_row,
    mark_name,
    open_leika,
    set_visibility,
    wait_until,
)

# Record every socket the page opens, so a test can close one directly, and
# hold what the page sends while `window.heldSends` is a list.
RECORD_SOCKETS = """(() => {
    const BrowserWebSocket = window.WebSocket;
    window.connectionTestSockets = [];
    window.WebSocket = class extends BrowserWebSocket {
        constructor(...args) {
            super(...args);
            window.connectionTestSockets.push(this);
        }
        send(data) {
            if (window.heldSends) window.heldSends.push(() => super.send(data));
            else super.send(data);
        }
    };
})();"""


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
    expect(page.locator(MARK)).to_have_attribute(
        "aria-label", mark_name("Connected"), timeout=15_000
    )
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
    # Holding the page's subscription keeps its stream, and the GUI the
    # server sent ahead of it, from completing.
    page.evaluate("() => { window.heldSends = []; }")
    set_visibility(page, "visible")
    page.wait_for_function("() => window.heldSends.length > 0")
    wait_until(lambda: len(server.clients) == 1)
    page.wait_for_timeout(300)
    expect(gui.get_by_text("Removed", exact=True)).to_be_visible()
    expect(gui.get_by_text("Added", exact=True)).to_have_count(0)
    expect(gui.locator("[inert]:not([hidden])")).to_have_count(1)
    expect(page.locator("[data-leika-page-menu]")).to_be_visible()
    if phone:
        assert box(sheet)["height"] == height

    page.evaluate(
        "() => { const held = window.heldSends; window.heldSends = null; held.forEach((send) => send()); }"
    )
    expect(page.locator(READY)).to_be_visible()
    expect(gui.get_by_text("Added", exact=True)).to_be_visible()
    expect(gui.get_by_text("Removed", exact=True)).to_have_count(0)
    expect(gui.locator("[inert]")).to_have_count(0)
    # The same server's controls are the same controls, never remounted.
    assert find_gui_row(page, "Gain").evaluate("row => row === window.keptRow")
    set_slider(page, slider, "Gain")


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

    page.evaluate("() => { window.heldSends = []; window.connectionTestSockets.at(-1).close(); }")
    page.wait_for_function("() => window.heldSends.length > 0")
    wait_until(lambda: len(server.clients) == 1)
    expect(dialog).to_have_attribute("inert", "")
    field.click(force=True)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    expect(dialog).to_be_visible()
    expect(field).to_have_attribute("aria-checked", "true")

    page.evaluate(
        "() => { const held = window.heldSends; window.heldSends = null; held.forEach((send) => send()); }"
    )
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
    scene = server.panes.add_viser(server.url + "/missing-scene", pane_id="scene")
    slider = server.gui.add_slider("Gain", 0.5, min=0.0, max=1.0, step=0.1)
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, server.url)
    video = page.locator('[data-viewport-pane="video"] video')
    expect(video).to_have_count(1)
    page.wait_for_function('document.querySelector("video")?.readyState >= 3')
    video.evaluate("""v => {
        window.keptVideo = v; v.pause(); v.currentTime = .8; v.playbackRate = 1.5;
        window.keptFrame = document.querySelector('iframe');
    }""")
    # A group's panel row is unlabeled; a lone video's bar names its pane.
    subject = "" if grouped else " Task"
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
    assert video.evaluate("""v => v === window.keptVideo && v.paused &&
        Math.floor(v.currentTime * 10) === 8 && v.playbackRate === 1.5""")
    assert page.evaluate("window.keptFrame === document.querySelector('iframe')")
    assert frame.evaluate("window.reconnectMarker") == "kept"
    subject = "" if grouped else " Replayed video"
    expect(page.get_by_role("button", name=f"Loop{subject}", exact=True)).to_have_attribute(
        "aria-pressed", "false"
    )
    page.get_by_role("button", name=f"Next frame{subject}", exact=True).click()
    page.wait_for_function('Math.floor(document.querySelector("video").currentTime * 10) === 9')
    wait_until(lambda: len(server.clients) == 1 and not old_clients & set(server.clients))
    # The preserved page subscribes again on the new connection.
    wait_until(lambda: video_pane.has_viewers)
    set_slider(page, slider, "Gain")
    scene.update(server.url + "/changed-scene")
    page.wait_for_function("window.keptFrame !== document.querySelector('iframe')")
