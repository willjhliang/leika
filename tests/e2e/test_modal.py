"""Modals: dismissal is a round trip, so these assert on both ends of it."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import assert_dialog_on_top, open_leika, wait_until


def dialog(page: Page) -> Locator:
    return page.locator('[data-slot="dialog-content"]')


def open_modal(server, page: Page):
    handle = server.gui.add_modal("Details")
    with handle:
        server.gui.add_slider("Local control", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    surface = dialog(page)
    expect(surface).to_have_attribute("data-dialog-presentation", "dialog")
    state = surface.evaluate(
        """surface => {
          const overlay = [...document.querySelectorAll('[data-slot="dialog-overlay"]')]
            .find(element => element.dataset.dialogInstance === surface.dataset.dialogInstance);
          return {
            popupClasses: [...surface.classList],
            overlayClasses: [...overlay.classList],
            overlayPresentation: overlay.dataset.dialogPresentation,
            backdropFilter: getComputedStyle(overlay).backdropFilter,
          };
        }"""
    )
    assert {"duration-100", "data-open:animate-in", "data-open:zoom-in-95"}.issubset(
        state["popupClasses"]
    ), state
    assert {"duration-100", "data-open:animate-in"}.issubset(state["overlayClasses"]), state
    assert state["overlayPresentation"] == "dialog", state
    assert state["backdropFilter"] == "none", state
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


def test_a_preview_opened_from_a_modal_owns_the_top_layer(leika_server, leika_page):
    modal = leika_server.gui.add_modal("Details")
    with modal:
        leika_server.gui.add_preview_button(
            "Inspect report", b"# Nested report\n\nSome prose.\n", filename="nested.md"
        )
    outer = leika_page.locator('[data-slot="dialog-content"][data-dialog-presentation="dialog"]')
    outer.get_by_role("button", name="Inspect report", exact=True).click()
    viewer = leika_page.locator('[data-slot="dialog-content"][data-dialog-presentation="viewer"]')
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


def test_dismissing_closes_the_modal_for_every_client(leika_server, page):
    """A modal on `server.gui` is global, so its dismissal is too."""
    handle = leika_server.gui.add_modal("Details")
    with handle:
        leika_server.gui.add_text(None, "Shared across clients.", editable=False, markdown=True)
    second = page.context.new_page()
    try:
        for each in (page, second):
            open_leika(each, leika_server.url)
            expect(dialog(each)).to_be_visible()
        page.locator('[data-slot="dialog-close"]').click()
        expect(dialog(page)).to_have_count(0)
        expect(dialog(second)).to_have_count(0)
        wait_until(lambda: handle._impl.removed, timeout=5.0)
    finally:
        second.close()
