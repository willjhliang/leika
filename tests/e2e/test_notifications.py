"""Notifications from the server API to the rendered toast;
``notifications.test.ts`` pins how their properties map to a toast."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import box, open_leika

DESCRIPTION = '[data-slot="toast-description"]'
CLOSE = '[data-slot="toast-close"]'


@pytest.fixture()
def notify_page(leika_server, page: Page) -> Page:
    leika_server.gui.configure_theme(control_layout="floating", theme="dark")
    return open_leika(page, leika_server.url)


def toasts(page: Page) -> Locator:
    return page.locator('[data-slot="toast"]')


def toast_titled(page: Page, title: str) -> Locator:
    return toasts(page).filter(has=page.locator('[data-slot="toast-title"]', has_text=title))


def test_notifications_render_their_parts_and_close_on_request(leika_server, notify_page):
    long_title = "A title long enough to fill the row and reach the corner"
    closable = leika_server.gui.add_notification(
        long_title,
        "Body copy that wraps onto a second line so the toast is tall.",
        with_close_button=True,
        auto_close_seconds=None,
    )
    leika_server.gui.add_notification("Export finished", "Wrote 12 files.", auto_close_seconds=None)
    leika_server.gui.add_notification("Saved", with_close_button=False, auto_close_seconds=None)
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
    target.locator(CLOSE).click()
    expect(target).to_have_count(0)
    expect(toasts(notify_page)).to_have_count(2)

    # A dismissal is final: a late update does not bring the toast back.
    closable.update(body="Still going")
    notify_page.wait_for_timeout(500)
    expect(target).to_have_count(0)


def test_handle_drives_the_notification_through_its_lifecycle(leika_server, notify_page):
    leika_server.gui.add_notification("Brief", auto_close_seconds=1.0)
    expect(toast_titled(notify_page, "Brief")).to_have_count(1)
    handle = leika_server.gui.add_notification(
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


def test_toasts_clear_a_left_docked_panel_from_the_start(leika_server, page):
    """Toasts anchor bottom-left, where a left-docked panel stands, whether it
    was dragged there or configured there."""
    leika_server.gui.configure_theme(control_layout="left", theme="dark")
    open_leika(page, leika_server.url)
    panel = page.get_by_test_id("control-panel")
    expect(panel).to_have_attribute("data-leika-placement", "left")
    leika_server.gui.add_notification("Export finished", "Wrote 12 files.", auto_close_seconds=None)
    toast = toast_titled(page, "Export finished")
    expect(toast).to_be_visible()
    panel_box = box(panel)
    assert box(toast)["x"] >= panel_box["x"] + panel_box["width"] - 1.0
