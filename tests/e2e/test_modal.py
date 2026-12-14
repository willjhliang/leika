"""Modals: a dismissal closes the modal at once and asks Python to remove it,
so these assert on both ends of it, and a modal Python removes plays its exit
too. test_popup_motion.py covers how dialogs move."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import (
    assert_dialog_on_top,
    box,
    open_leika,
    slow_transitions,
    wait_for_scheme,
    wait_until,
)

PATH = (
    "/mnt/datasets/allegro/episodes/2025-09-14/IMG_20250914_183022_HDR_portrait_edited_edited.npz"
)


def dialog(page: Page) -> Locator:
    return page.locator('[data-slot="dialog-content"]')


def open_modal(server, page: Page):
    handle = server.gui.add_modal("Details")
    with handle:
        server.gui.add_slider("Local control", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    surface = dialog(page)
    expect(surface).to_be_visible()
    # Popups' one motion: 100ms on Leika's curve, with an undimmed backdrop.
    state = surface.evaluate(
        """surface => {
          const popup = getComputedStyle(surface);
          const overlay = getComputedStyle(document.querySelector('[data-slot="dialog-overlay"]'));
          return {
            popup: [popup.transitionProperty, popup.transitionDuration, popup.transitionTimingFunction],
            overlay: [overlay.transitionProperty, overlay.transitionDuration],
            backdropFilter: overlay.backdropFilter,
          };
        }"""
    )
    assert state == {
        "popup": ["opacity, scale, translate", "0.1s", "cubic-bezier(0.23, 1, 0.32, 1)"],
        "overlay": ["opacity", "0.1s"],
        "backdropFilter": "none",
    }, state
    return handle


def test_each_dismissal_gesture_closes_and_tears_down(leika_server, leika_page):
    """The close button, a click outside and Escape all remove the modal in
    Python, and a removed modal cannot be filled again."""
    for dismiss in (
        lambda: leika_page.locator('[data-slot="dialog-close"]').click(),
        # The backdrop covers the viewport, so its corner is outside the popup.
        lambda: leika_page.locator('[data-slot="dialog-overlay"]').click(position={"x": 5, "y": 5}),
        lambda: leika_page.keyboard.press("Escape"),
    ):
        modal = open_modal(leika_server, leika_page)
        dismiss()
        expect(dialog(leika_page)).to_have_count(0)
        wait_until(lambda: modal._impl.removed, timeout=5.0)
    assert modal._impl.children == {}
    assert modal.id not in leika_server.gui._handles
    with pytest.raises(RuntimeError, match="removed GuiModalHandle"):
        with modal:
            pass


def test_a_dismissal_closes_at_once_with_its_controls(leika_server, leika_page):
    """The modal plays its exit, controls and all, without waiting on the
    server, and Python removes it."""
    page = leika_page
    modal = open_modal(leika_server, page)
    slow_transitions(page, '[data-slot="dialog-content"]', "1s")
    expect(dialog(page)).to_have_css("opacity", "1")
    page.keyboard.press("Escape")
    expect(dialog(page)).to_have_attribute("data-ending-style", "")
    expect(dialog(page).get_by_role("slider")).to_be_visible()
    expect(dialog(page)).to_have_count(0)
    wait_until(lambda: modal._impl.removed, timeout=5.0)


def test_a_modal_python_closes_plays_its_exit_with_its_controls(leika_server, leika_page):
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    modal = open_modal(leika_server, page)
    slow_transitions(page, '[data-slot="dialog-content"]', "1s")
    expect(dialog(page)).to_have_css("opacity", "1")
    modal.close()
    expect(dialog(page)).to_have_attribute("data-ending-style", "")
    expect(dialog(page).get_by_role("slider")).to_be_visible()
    expect(dialog(page)).to_have_count(0)


def test_a_scheme_change_restyles_at_once_and_lets_a_closing_modal_leave(leika_server, leika_page):
    """A scheme change starts no transitions, but one already running plays
    out: cut short, a closing modal's exit would never end, leaving its
    backdrop over the page."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference", color_scheme="light")
    modal = open_modal(leika_server, page)
    slow_transitions(page, '[data-slot="dialog-content"]', "1s")
    expect(dialog(page)).to_have_css("opacity", "1")
    modal.close()
    expect(dialog(page)).to_have_attribute("data-ending-style", "")
    page.emulate_media(color_scheme="dark")
    wait_for_scheme(page, "dark")
    started = page.evaluate(
        """() => document.getAnimations()
            .filter(a => a instanceof CSSTransition && /color/.test(a.transitionProperty))
            .map(a => a.transitionProperty)"""
    )
    assert started == []
    expect(dialog(page)).to_have_count(0)
    expect(page.locator('[data-slot="dialog-overlay"]')).to_have_count(0)


def test_a_long_modal_scrolls_its_controls_under_a_fixed_title(gui, leika_page):
    page = leika_page
    page.set_viewport_size({"width": 960, "height": 400})
    with gui.add_modal("Many rows"):
        for index in range(30):
            gui.add_checkbox(f"Row {index}", initial_value=True)
    surface = dialog(page)
    last = surface.get_by_role("checkbox", name="Row 29")
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport()
    state = surface.evaluate(
        """surface => {
          const scroller = surface.querySelector('[data-leika-gui-container]').parentElement;
          return {popupScroll: surface.scrollTop, scrolled: scroller.scrollTop > 0,
                  overscroll: getComputedStyle(scroller).overscrollBehaviorY};
        }"""
    )
    assert state == {"popupScroll": 0, "scrolled": True, "overscroll": "contain"}, state
    title = surface.locator('[data-slot="dialog-title"]')
    expect(title).to_be_in_viewport()
    assert box(title)["y"] >= box(surface)["y"]


def test_a_long_title_wraps_clear_of_the_close_button(gui, leika_page):
    """A wrapped title keeps air between its lines."""
    with gui.add_modal("Export failed " + PATH):
        gui.add_vector("Position", (1.0, 2.0, 3.0))
    surface = dialog(leika_page)
    expect(surface).to_be_visible()
    assert surface.evaluate("el => el.scrollWidth <= el.clientWidth")
    title = box(surface.locator('[data-slot="dialog-title"]'))
    close = box(surface.locator('[data-slot="dialog-close"]'))
    assert title["x"] + title["width"] <= close["x"], (title, close)
    assert title["height"] > close["height"], title
    spacing = surface.locator('[data-slot="dialog-title"]').evaluate(
        "el => parseFloat(getComputedStyle(el).lineHeight) / parseFloat(getComputedStyle(el).fontSize)"
    )
    assert spacing == pytest.approx(1.375), spacing


def test_a_server_modal_focuses_its_first_field_unless_the_screen_is_touch(
    leika_server, leika_page
):
    rename = leika_server.gui.add_modal("Rename")
    with rename:
        leika_server.gui.add_text("Name", "")
    expect(dialog(leika_page).get_by_role("textbox", name="Name")).to_be_focused()
    leika_page.keyboard.press("Escape")
    wait_until(lambda: rename._impl.removed, timeout=5.0)

    # Over a link the field can arrive after the modal opened, which takes
    # focus all the same.
    late = leika_server.gui.add_modal("Rename later")
    window = leika_page.get_by_role("dialog", name="Rename later")
    expect(window.get_by_role("button", name="Close")).to_be_focused()
    with late:
        leika_server.gui.add_text("Name", "")
    expect(window.get_by_role("textbox", name="Name")).to_be_focused()
    leika_page.keyboard.press("Escape")
    wait_until(lambda: late._impl.removed, timeout=5.0)

    # On a touch screen that would raise the keyboard over the modal.
    context = leika_page.context.browser.new_context(
        viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        with leika_server.gui.add_modal("Rename again"):
            leika_server.gui.add_text("Name", "")
        expect(phone.get_by_role("dialog", name="Rename again")).to_be_focused()
    finally:
        context.close()


def test_a_preview_opened_from_a_modal_owns_the_top_layer(leika_server, leika_page):
    modal = leika_server.gui.add_modal("Details")
    with modal:
        leika_server.gui.add_preview_button(
            "Inspect report", b"# Nested report\n\nSome prose.\n", filename="nested.md"
        )
    outer = leika_page.get_by_role("dialog", name="Details")
    outer.get_by_role("button", name="Inspect report", exact=True).click()
    viewer = dialog(leika_page).filter(has_not=leika_page.locator("[data-leika-gui-container]"))
    expect(viewer).to_be_visible()
    assert_dialog_on_top(viewer)
    expect(viewer).to_be_focused()

    # Escape closes only the topmost viewer.
    leika_page.keyboard.press("Escape")
    expect(viewer).to_have_count(0)
    expect(outer).to_be_visible()
    outer.locator('[data-slot="dialog-close"]').click()
    expect(outer).to_have_count(0)
    wait_until(lambda: modal._impl.removed, timeout=5.0)
