"""Notifications from the server API to the rendered toast;
``notifications.test.ts`` pins how their properties map to a toast, and
test_control_panel.py where toasts stand beside a docked panel."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import (
    READY,
    RECORD_SOCKETS,
    RELEASE_FRAMES,
    box,
    open_leika,
    record_frames,
    recorded_frames,
    set_visibility,
    wait_until,
)

DESCRIPTION = '[data-slot="toast-description"]'
CLOSE = '[data-slot="toast-close"]'
PATH = (
    "/mnt/datasets/allegro/episodes/2025-09-14/IMG_20250914_183022_HDR_portrait_edited_edited.npz"
)


@pytest.fixture()
def notify_page(leika_server, page: Page) -> Page:
    leika_server.gui.configure_theme(control_layout="floating", theme="dark")
    return open_leika(page, leika_server.url)


def toasts(page: Page) -> Locator:
    return page.locator('[data-slot="toast"]')


def toast_titled(page: Page, title: str) -> Locator:
    return toasts(page).filter(has=page.locator('[data-slot="toast-title"]', has_text=title))


def test_a_notification_the_viewer_closed_stays_closed_in_that_tab(leika_server, gui, notify_page):
    gui.add_notification("Kept", auto_close_seconds=None)
    gui.add_notification("Closed here", auto_close_seconds=None)
    expect(toasts(notify_page)).to_have_count(2)
    toast_titled(notify_page, "Closed here").locator(CLOSE).click()
    expect(toasts(notify_page)).to_have_count(1)
    # Python still shows both, so a reload replays both, but this tab keeps
    # closed the one its viewer closed. Another tab shows both.
    open_leika(notify_page, leika_server.url)
    expect(toast_titled(notify_page, "Kept")).to_be_visible()
    expect(toast_titled(notify_page, "Closed here")).to_have_count(0)
    other = open_leika(notify_page.context.new_page(), leika_server.url)
    expect(toasts(other)).to_have_count(2)


def test_a_reconnect_keeps_the_notifications_python_still_shows_on_screen(leika_server, gui, page):
    """A toast stays through a reconnect, the same element rather than closed
    and shown again; one Python removed meanwhile closes once the replay ends."""
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, leika_server.url)
    gui.add_notification("Kept", auto_close_seconds=None)
    removed = gui.add_notification("Removed", auto_close_seconds=None)
    expect(toasts(page)).to_have_count(2)
    toast_titled(page, "Kept").evaluate("toast => { window.keptToast = toast; }")

    # Dropped while hidden, the page waits to reconnect until it is shown.
    set_visibility(page, "hidden")
    page.evaluate("() => window.connectionTestSockets.at(-1).close()")
    wait_until(lambda: not leika_server.clients)
    removed.remove()
    page.evaluate("() => { window.heldFrames = []; }")
    set_visibility(page, "visible")
    page.wait_for_function("() => window.heldFrames.length > 0")
    page.wait_for_timeout(300)
    expect(toasts(page)).to_have_count(2)

    page.evaluate(RELEASE_FRAMES)
    expect(page.locator(READY)).to_be_visible()
    expect(toast_titled(page, "Removed")).to_have_count(0)
    expect(toasts(page)).to_have_count(1)
    assert toast_titled(page, "Kept").evaluate("toast => toast === window.keptToast")


def test_notifications_render_their_parts_and_close_on_request(gui, notify_page):
    long_title = "A title long enough to fill the row and reach the corner"
    closable = gui.add_notification(
        long_title,
        "Body copy that wraps onto a second line so the toast is tall.",
        with_close_button=True,
        auto_close_seconds=None,
    )
    gui.add_notification("Export finished", "Wrote 12 files.", auto_close_seconds=None)
    gui.add_notification("Saved", with_close_button=False, auto_close_seconds=None)
    expect(toasts(notify_page)).to_have_count(3)
    expect(toast_titled(notify_page, "Export finished").locator(DESCRIPTION)).to_have_text(
        "Wrote 12 files."
    )
    # An empty body leaves no blank line, and the close button is opt-out.
    saved = toast_titled(notify_page, "Saved")
    expect(saved.locator(DESCRIPTION)).to_have_count(0)
    expect(saved.locator(CLOSE)).to_have_count(0)

    # The stack expands on hover, which only the front toast takes.
    saved.hover()
    target = toast_titled(notify_page, long_title)
    expect(target).to_have_attribute("data-expanded", "")
    # The close button sits in the corner like a dialog's, clear of the text;
    # layout offsets, so an entering animation cannot skew them.
    corner = target.locator(CLOSE).evaluate(
        """el => {
            const style = getComputedStyle(el);
            const close = el.getBoundingClientRect();
            return {
                position: style.position,
                top: style.top,
                right: style.right,
                overlapsText: [...el.closest('[data-slot="toast"]').querySelectorAll(
                    '[data-slot="toast-title"], [data-slot="toast-description"]'
                )].some((text) => {
                    const a = text.getBoundingClientRect();
                    return a.right > close.left && a.top < close.bottom && a.bottom > close.top;
                }),
            };
        }"""
    )
    assert corner == {"position": "absolute", "top": "8px", "right": "8px", "overlapsText": False}
    expect(target.locator(CLOSE)).to_have_accessible_name("Dismiss notification")
    target.locator(CLOSE).click()
    expect(target).to_have_count(0)
    expect(toasts(notify_page)).to_have_count(2)

    # A dismissal is final: a late update does not bring the toast back.
    closable.update(body="Still going")
    notify_page.wait_for_timeout(500)
    expect(target).to_have_count(0)


def test_handle_drives_the_notification_through_its_lifecycle(gui, notify_page):
    gui.add_notification("Brief", auto_close_seconds=1.0)
    expect(toast_titled(notify_page, "Brief")).to_have_count(1)
    handle = gui.add_notification(
        "Rendering", "Frame 1 of 100", loading=True, auto_close_seconds=None
    )
    toast = toast_titled(notify_page, "Rendering")
    spinner = toast.locator('[data-slot="toast-icon"] .animate-spin')
    expect(spinner).to_have_count(1)
    handle.loading = False
    expect(spinner).to_have_count(0)
    expect(toast).to_have_count(1)

    # An update replaces the toast rather than stacking a second one.
    handle.update(title="Rendering", body="Frame 50 of 100")
    expect(toast.locator(DESCRIPTION)).to_have_text("Frame 50 of 100")
    expect(toast).to_have_count(1)
    handle.remove()
    expect(toast).to_have_count(0)
    expect(toast_titled(notify_page, "Brief")).to_have_count(0)


def swipe(page: Page, toast: Locator, dx: float, dy: float) -> None:
    """Drag from the toast's top padding, clear of its text and buttons."""
    bounds = box(toast)
    x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + 8
    page.mouse.move(x, y)
    page.mouse.down()
    for step in range(1, 11):
        page.mouse.move(x + dx * step / 10, y + dy * step / 10)
    page.mouse.up()


def test_toasts_swipe_away_down_or_left_unless_the_server_pins_them(gui, notify_page):
    """Toasts sit at the bottom left, so they leave down or left; one the
    server shows without a close button takes no swipe or Escape either."""
    page = notify_page
    pinned_handle = gui.add_notification("Pinned", with_close_button=False, auto_close_seconds=None)
    pinned = toast_titled(page, "Pinned")
    expect(pinned).to_have_count(1)
    swipe(page, pinned, -200, 0)
    swipe(page, pinned, 0, 120)
    pinned.focus()
    page.keyboard.press("Escape")
    page.wait_for_timeout(600)
    expect(pinned).to_have_count(1)
    pinned_handle.remove()
    expect(pinned).to_have_count(0)

    gui.add_notification("Loose", auto_close_seconds=None)
    loose = toast_titled(page, "Loose")
    expect(loose).to_have_count(1)
    # Toward the canvas does nothing.
    swipe(page, loose, 200, 0)
    page.wait_for_timeout(600)
    expect(loose).to_have_count(1)
    swipe(page, loose, -200, 0)
    expect(loose).to_have_count(0)


def test_long_text_wraps_inside_keeps_its_line_breaks_and_selects(gui, notify_page):
    gui.add_notification(
        "Export failed: " + PATH,
        body='Traceback (most recent call last):\n  File "' + PATH + '", line 42\nValueError: bad',
        auto_close_seconds=None,
    )
    toast = toast_titled(notify_page, "Export failed")
    expect(toast).to_have_count(1)
    state = toast.evaluate(
        """toast => {
          const title = toast.querySelector('[data-slot="toast-title"]');
          const body = toast.querySelector('[data-slot="toast-description"]');
          return {
            fits: [title, body].every((part) => part.scrollWidth <= part.clientWidth),
            lines: body.innerText.split('\\n').length,
            select: getComputedStyle(body).userSelect,
          };
        }"""
    )
    assert state == {"fits": True, "lines": 3, "select": "text"}, state


def test_under_reduced_motion_a_toast_fades_in_and_out_in_place(gui, notify_page):
    page = notify_page
    sample = """() => {
      const toast = document.querySelector('[data-slot="toast"]');
      if (toast === null) return null;
      return [Math.round(toast.getBoundingClientRect().top), Number(getComputedStyle(toast).opacity)];
    }"""
    record_frames(page, sample)
    handle = gui.add_notification("Saved", auto_close_seconds=None)
    expect(toasts(page)).to_have_count(1)
    page.wait_for_timeout(400)
    entering = [frame for frame in recorded_frames(page) if frame is not None]
    assert len({top for top, _ in entering}) == 1, entering
    assert min(opacity for _, opacity in entering) < 1, entering

    record_frames(page, sample)
    handle.remove()
    expect(toasts(page)).to_have_count(0)
    leaving = [frame for frame in recorded_frames(page) if frame is not None]
    assert len({top for top, _ in leaving}) == 1, leaving
    assert min(opacity for _, opacity in leaving) < 1, leaving


def test_right_to_left_text_runs_from_its_own_start(gui, notify_page):
    """Each part takes its direction from its own text, so Hebrew or Arabic
    sits against the right edge while English beside it stays on the left."""
    gui.add_notification("שלום עולם", body="مرحبا بالعالم", auto_close_seconds=None)
    gui.add_notification("Export done", body="Saved", auto_close_seconds=None)
    directions = [
        toast.evaluate(
            """toast => ["toast-title", "toast-description"].map((slot) =>
                getComputedStyle(toast.querySelector(`[data-slot="${slot}"]`)).direction)"""
        )
        for toast in (toast_titled(notify_page, "שלום"), toast_titled(notify_page, "Export"))
    ]
    assert directions == [["rtl", "rtl"], ["ltr", "ltr"]]
