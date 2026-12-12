"""Every hover-revealed overlay follows one rule: shown while the pointer is
over its region, while keyboard focus is anywhere in that region, while one of
its popups is open, and always on devices without hover. A click's focus does
not hold it open."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

import leika

from .utils import CLIP, open_leika

IMAGE = np.zeros((24, 32, 3), dtype=np.uint8)


class Overlay(NamedTuple):
    region: Locator
    overlay: Locator
    #: A control in the overlay that a click focuses without other effect, or
    #: None where clicking every control opens something.
    clicked: Locator | None
    #: A control in the region that keyboard focus reaches.
    focused: Locator


def pane_title(server: leika.Server, page: Page) -> Overlay:
    server.panes.add_image(IMAGE, pane_id="image", title="Image")
    handle = page.locator('[data-viewport-pane-handle="image"]')
    return Overlay(
        page.locator('[data-viewport-pane="image"]'),
        page.locator('[data-viewport-pane-title="image"]'),
        handle,
        handle,
    )


def video_bar(server: leika.Server, page: Page) -> Overlay:
    server.panes.add_video(CLIP, pane_id="video", title="Clip", autoplay=False)
    loop = page.get_by_role("button", name="Loop Clip", exact=True)
    return Overlay(
        page.locator('[data-viewport-pane="video"]'),
        page.get_by_role("group", name="Clip playback", exact=True),
        loop,
        # Focus in the pane's title reveals the bar too.
        page.locator('[data-viewport-pane-zoom="video"]'),
    )


def list_controls(server: leika.Server, page: Page) -> Overlay:
    server.gui.add_list("Tags", ("alpha", "beta"))
    row = page.locator("[data-leika-list-item]").first
    grip = row.locator("[data-leika-list-grip]")
    return Overlay(row, row.locator("[data-leika-list-controls]"), grip, grip)


def media_expand(server: leika.Server, page: Page) -> Overlay:
    server.gui.add_image(IMAGE, label="Preview")
    expand = page.get_by_role("button", name="Expand image", exact=True)
    surface = page.locator("[data-leika-reveal-region]", has=expand)
    return Overlay(surface, expand, None, expand)


OVERLAYS: dict[str, Callable[[leika.Server, Page], Overlay]] = {
    "pane title": pane_title,
    "video bar": video_bar,
    "list controls": list_controls,
    "media expand": media_expand,
}


def look_away(page: Page) -> None:
    page.mouse.move(1, 1)


def blur(page: Page) -> None:
    page.evaluate("() => document.activeElement?.blur()")


@pytest.mark.parametrize("kind", OVERLAYS)
def test_an_overlay_shows_for_the_pointer_and_the_keyboard_but_not_a_click(
    leika_server, leika_page, kind
):
    page = leika_page
    region, overlay, clicked, focused = OVERLAYS[kind](leika_server, page)
    expect(focused).to_be_attached(timeout=10_000)
    look_away(page)
    expect(overlay).to_have_css("opacity", "0")
    region.hover()
    expect(overlay).to_have_css("opacity", "1")
    look_away(page)
    expect(overlay).to_have_css("opacity", "0")

    if clicked is not None:
        region.hover()
        clicked.click()
        expect(clicked).to_be_focused()
        look_away(page)
        expect(overlay).to_have_css("opacity", "0")

    # After a key press, the focus that follows is keyboard focus.
    blur(page)
    page.keyboard.press("Shift")
    focused.focus()
    assert focused.evaluate("e => e.matches(':focus-visible')")
    expect(overlay).to_have_css("opacity", "1")
    blur(page)
    expect(overlay).to_have_css("opacity", "0")


def test_an_open_popup_holds_its_overlay(leika_server, leika_page):
    page = leika_page
    region, overlay, _, _ = video_bar(leika_server, page)
    region.hover()
    page.get_by_role("combobox", name="Clip playback speed", exact=True).click()
    menu = page.get_by_role("listbox")
    expect(menu).to_be_visible()
    look_away(page)
    expect(overlay).to_have_css("opacity", "1")
    # The pane's title shares the region, so it holds too.
    expect(page.locator('[data-viewport-pane-title="video"]')).to_have_css("opacity", "1")
    page.get_by_role("option", name="2×", exact=True).click()
    expect(menu).to_have_count(0)
    look_away(page)
    expect(overlay).to_have_css("opacity", "0")


def test_overlays_always_show_without_hover(leika_server, page):
    context = page.context.browser.new_context(
        viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        overlays = [build(leika_server, phone) for build in OVERLAYS.values()]
        for _, overlay, _, focused in overlays:
            expect(focused).to_be_attached(timeout=10_000)
            expect(overlay).to_have_css("opacity", "1")
        # The pane's own title shows beside a video's bar.
        expect(phone.locator('[data-viewport-pane-title="video"]')).to_have_css("opacity", "1")
        # A list entry leaves room for its shown controls, and its remove
        # takes a tap.
        entry = phone.locator("[data-leika-list-entry]").first
        expect(entry).to_have_css("padding-right", "40px")
        phone.get_by_role("button", name="Remove entry 2", exact=True).tap()
        expect(phone.locator("[data-leika-list-item]")).to_have_count(1)
    finally:
        context.close()
