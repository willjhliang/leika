"""The command palette's dialog; test_gui_interactions.py covers searching
and running commands."""

from __future__ import annotations

from playwright.sync_api import expect

from .utils import open_leika


def test_the_palette_opens_and_closes_at_once_titled_from_inside(gui, leika_page):
    """The keyboard opens it, so it does not animate, even with motion
    allowed; its hidden title lives inside it, not over the page."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    gui.add_command("Reset layout", lambda: None)
    page.add_style_tag(
        content='[data-slot="dialog-content"] { transition-duration: 3s !important;'
        " animation-duration: 3s !important; }"
    )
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
