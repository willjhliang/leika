"""The command palette's dialog and Leika's own Reset panes command;
test_gui_interactions.py covers searching and running the program's
commands."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from .utils import (
    READY,
    box,
    find_gui_input,
    find_gui_row,
    open_leika,
    slow_transitions,
    wait_until,
)


def expect_palette_labels(page: Page, labels: list[str]) -> None:
    """Open the palette from the keyboard, expect its commands to be those
    labeled `labels`, in order, and close it."""
    page.keyboard.press("Control+K")
    palette = page.locator("[data-leika-command-palette]")
    # Each row reads its label, then its description.
    expect(palette.locator("[data-leika-command-action]")).to_have_text(
        [re.compile("^" + re.escape(label)) for label in labels]
    )
    page.keyboard.press("Escape")
    expect(palette).to_have_count(0)


def pane_boxes(page: Page, pane_ids: tuple[str, ...]) -> dict[str, dict[str, float]]:
    return {pane_id: box(page.locator(f'[data-viewport-pane="{pane_id}"]')) for pane_id in pane_ids}


def test_the_palette_opens_and_closes_at_once_titled_from_inside(gui, leika_page):
    """The keyboard opens it, so it does not animate, even with motion
    allowed; its hidden title lives inside it, not over the page."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    gui.add_command("Reset layout", lambda: None)
    slow_transitions(page, '[data-slot="dialog-content"]')
    expect(page.get_by_role("button", name="Command palette")).to_be_visible()
    expect(page.get_by_text("Commands", exact=True)).to_have_count(0)

    page.keyboard.press("Control+K")
    palette = page.get_by_role("dialog", name="Commands")
    expect(palette).to_be_visible()
    expect(palette).to_have_accessible_description("Search for a command to run.")
    state = palette.evaluate(
        "el => [getComputedStyle(el).opacity, el.getAnimations().length,"
        " el.contains(document.getElementById(el.getAttribute('aria-labelledby')))]"
    )
    assert state == ["1", 0, True], state
    search = palette.get_by_role("combobox", name="Search commands")
    expect(search).to_have_attribute("placeholder", "Search commands…")
    search.fill("zzz")
    expect(palette.get_by_text("No commands found.", exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    expect(palette).to_have_count(0, timeout=1_000)


def test_the_palette_search_is_16px_on_touch_screens(leika_server, page):
    """Smaller text in a focused field makes mobile browsers zoom the page."""
    leika_server.gui.add_command("Reset layout", lambda: None)
    desktop = open_leika(page, leika_server.url)
    desktop.keyboard.press("Control+K")
    expect(desktop.get_by_role("combobox", name="Search commands")).to_have_css("font-size", "13px")

    context = page.context.browser.new_context(
        viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        phone.keyboard.press("Control+K")
        expect(phone.get_by_role("combobox", name="Search commands")).to_have_css(
            "font-size", "16px"
        )
    finally:
        context.close()


def test_shortcuts_skip_only_fields_that_take_typed_text(leika_server, leika_page):
    """A slider keeps focus after the pointer moves it, and takes no typed
    text, so hotkeys and Escape's pane restore still answer; in a text field
    the same key is text."""
    page = leika_page
    triggered: list[str] = []
    leika_server.gui.add_command("Save run", lambda: triggered.append("save"), hotkey="S")
    leika_server.gui.add_slider("Alpha", min=0.0, max=1.0, step=0.1, initial_value=0.5)
    note = leika_server.gui.add_text("Note", initial_value="")
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    zoom = page.locator('[data-viewport-pane-zoom="first"]')
    zoom.click()
    expect(zoom).to_have_attribute("aria-pressed", "true")

    slider = find_gui_row(page, "Alpha")
    slider.locator('[data-slot="slider-thumb"]').click()
    expect(slider.locator('input[type="range"]')).to_be_focused()
    page.keyboard.press("s")
    wait_until(lambda: triggered == ["save"])
    page.keyboard.press("Escape")
    expect(zoom).to_have_attribute("aria-pressed", "false")

    field = find_gui_input(page, "Note")
    field.click()
    page.keyboard.press("s")
    wait_until(lambda: note.value == "s")
    assert triggered == ["save"]


def test_closing_the_palette_hands_focus_back_to_where_it_was(leika_server, leika_page):
    """Opened from the canvas, the palette leaves focus on the page as it
    closes, so the next Escape restores a zoomed pane; opened from its
    button, it hands focus back to the button, whose tooltip stays closed for
    a keyboard close."""
    page = leika_page
    leika_server.gui.add_command("Save run", lambda: None)
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    palette = page.locator("[data-leika-command-palette]")
    trigger = page.locator("[data-leika-command-palette-trigger]")
    tooltip = page.locator('[data-slot="tooltip-content"]')
    zoom = page.locator('[data-viewport-pane-zoom="first"]')

    # The button had focus last: a stale fallback would hand it back there.
    trigger.click()
    page.keyboard.press("Escape")
    expect(palette).to_have_count(0)
    zoom.click()
    expect(zoom).to_have_attribute("aria-pressed", "true")
    page.locator('[data-viewport-pane="first"]').click()
    page.keyboard.press("Control+K")
    expect(palette).to_be_visible()
    page.keyboard.press("Escape")
    expect(palette).to_have_count(0)
    assert page.evaluate("document.activeElement === document.body")
    page.keyboard.press("Escape")
    expect(zoom).to_have_attribute("aria-pressed", "false")

    # Away from the button, a tooltip could only come from focus.
    trigger.click()
    expect(palette).to_be_visible()
    page.mouse.move(5, 690)
    page.keyboard.press("Enter")
    expect(palette).to_have_count(0)
    expect(trigger).to_be_focused()
    page.wait_for_timeout(300)
    expect(tooltip).to_have_count(0)


def test_the_list_sits_as_far_from_the_search_box_as_from_the_edges(gui, leika_page):
    """No heading names the list, only its accessible name: the items sit as
    far from the search box and from the popup's sides and bottom as the
    search box sits from the popup's edges, and the keyboard moves through
    them."""
    page = leika_page
    gui.add_command("Save run", lambda: None, description="Write the checkpoint")
    gui.add_command("Export frames", lambda: None)
    expect(page.get_by_role("button", name="Command palette")).to_be_visible()
    page.keyboard.press("Control+K")
    palette = page.get_by_role("dialog", name="Commands")
    items = palette.locator("[data-leika-command-action]")
    expect(items).to_have_count(2)
    expect(palette.locator("[cmdk-group-heading]")).to_have_count(0)
    expect(palette.get_by_text("Commands", exact=True)).to_have_count(1)
    expect(palette.get_by_role("listbox", name="Commands")).to_have_count(1)

    popup, search = box(palette), box(palette.locator('[data-slot="input-group"]'))
    first, last = box(items.first), box(items.last)
    inset = search["y"] - popup["y"]
    assert inset == 8
    assert search["x"] - popup["x"] == inset
    assert first["y"] - (search["y"] + search["height"]) == pytest.approx(inset, abs=0.5)
    for item in (first, last):
        assert item["x"] - popup["x"] == pytest.approx(inset, abs=0.5)
        assert popup["x"] + popup["width"] - item["x"] - item["width"] == pytest.approx(
            inset, abs=0.5
        )
    assert popup["y"] + popup["height"] - last["y"] - last["height"] == pytest.approx(
        inset, abs=0.5
    )

    expect(items.first).to_have_attribute("aria-selected", "true")
    page.keyboard.press("ArrowDown")
    expect(items.last).to_have_attribute("aria-selected", "true")
    page.keyboard.press("ArrowUp")
    expect(items.first).to_have_attribute("aria-selected", "true")


def test_reset_panes_is_offered_while_the_page_shows_a_pane(leika_server, leika_page):
    """The palette lists Reset panes after the program's commands, and only
    while the page lays out a pane; without the program's, it offers the
    palette alone."""
    page = leika_page
    trigger = page.locator("[data-leika-command-palette-trigger]")
    expect(trigger).to_have_count(0)
    only = leika_server.panes.add_pane(pane_id="only", title="Only")
    expect(trigger).to_be_visible()
    expect_palette_labels(page, ["Reset panes"])

    leika_server.gui.add_command("Save run", lambda: None)
    expect_palette_labels(page, ["Save run", "Reset panes"])
    only.visible = False
    expect(page.locator('[data-viewport-pane="only"]')).to_have_count(0)
    expect_palette_labels(page, ["Save run"])
    leika_server.gui.reset()
    expect(trigger).to_have_count(0)
    page.keyboard.press("Control+K")
    expect(page.locator("[data-leika-command-palette]")).to_have_count(0)


def test_reset_panes_returns_them_to_where_the_program_placed_them(leika_server, page):
    """Reset panes puts the page's panes where a browser that never saw the
    page puts them, a pane the program added after the viewer rearranged them
    included, and restores a zoomed pane. That arrangement is the one saved,
    so a reload keeps it."""
    leika_server.panes.add_pane(pane_id="scene", title="Scene")
    row = leika_server.panes.add_row(relative_to="scene", placement="bottom")
    row.add_pane(pane_id="left", title="Left")
    row.add_pane(pane_id="right", title="Right")
    open_leika(page, leika_server.url)
    pane_ids = ("scene", "left", "right", "added")

    # The viewer swaps the row's panes and makes it taller; then the program
    # adds a pane to the row, beside its last pane wherever that now is.
    page.locator('[data-viewport-pane-handle="left"]').focus()
    page.keyboard.press("Shift+ArrowRight")
    divider = page.locator('[data-viewport-divider-direction="column"]')
    divider.focus()
    divider.press("Shift+ArrowUp")
    row.add_pane(pane_id="added", title="Added")
    expect(page.locator('[data-viewport-pane="added"]')).to_be_visible()
    rearranged = pane_boxes(page, pane_ids)
    zoom = page.locator('[data-viewport-pane-zoom="scene"]')
    zoom.click()
    expect(zoom).to_have_attribute("aria-pressed", "true")

    context = page.context.browser.new_context(
        viewport=page.viewport_size, device_scale_factor=1, reduced_motion="reduce"
    )
    try:
        fresh = pane_boxes(open_leika(context.new_page(), leika_server.url), pane_ids)
    finally:
        context.close()
    assert rearranged != fresh

    def expect_fresh() -> None:
        for pane_id, shown in pane_boxes(page, pane_ids).items():
            assert shown == pytest.approx(fresh[pane_id], abs=0.5), pane_id

    page.keyboard.press("Control+K")
    palette = page.locator("[data-leika-command-palette]")
    reset = palette.locator("[data-leika-command-action]", has_text="Reset panes")
    expect(reset.locator("[data-leika-command-description]")).to_have_text(
        "Return this page's panes to where the program placed them"
    )
    reset.click()
    expect(palette).to_have_count(0)
    expect(zoom).to_have_attribute("aria-pressed", "false")
    expect_fresh()
    page.reload()
    page.wait_for_selector(READY, timeout=15_000)
    expect_fresh()
