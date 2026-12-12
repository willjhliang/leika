"""The command palette's dialog; test_gui_interactions.py covers searching
and running commands."""

from __future__ import annotations

from playwright.sync_api import expect

from .utils import find_gui_input, find_gui_row, open_leika, slow_transitions, wait_until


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
