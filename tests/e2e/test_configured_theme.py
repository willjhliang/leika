"""`configure_theme(theme=...)` gives viewers a starting Theme setting: a
browser takes it on its first visit and when Python changes it, and keeps the
viewer's own choice through reloads and reconnects, which replay it."""

from __future__ import annotations

from playwright.sync_api import Locator, Page, expect

from .utils import READY, open_leika, wait_for_scheme

STORED_DARK = "localStorage.setItem('leika.settings.v4', JSON.stringify({darkMode: true}))"


def theme_setting(page: Page) -> Locator:
    """Open the Settings popout and return its Theme selection."""
    trigger = page.locator("[data-leika-settings-trigger]")
    if trigger.get_attribute("aria-expanded") != "true":
        trigger.click()
    return page.locator("[data-leika-settings-pane]:visible").get_by_role(
        "combobox", name="Theme", exact=True
    )


def choose_theme(page: Page, option: str) -> None:
    theme_setting(page).click()
    page.get_by_role("option", name=option, exact=True).click()


def reload(page: Page) -> None:
    page.reload()
    page.wait_for_selector(READY, timeout=15_000)


def test_a_configured_theme_starts_the_setting_and_the_viewer_keeps_theirs(leika_server, gui, page):
    page.emulate_media(color_scheme="light")
    gui.configure_theme(theme="dark")
    open_leika(page, leika_server.url)
    expect(theme_setting(page)).to_contain_text("Dark")
    wait_for_scheme(page, "dark")

    choose_theme(page, "Light")
    wait_for_scheme(page, "light")
    reload(page)
    expect(theme_setting(page)).to_contain_text("Light")
    wait_for_scheme(page, "light")
    # The same theme again is no change, live or replayed.
    gui.configure_theme(theme="dark")
    leika_server.flush()
    reload(page)
    expect(theme_setting(page)).to_contain_text("Light")

    # A change applies live, and once.
    page.emulate_media(color_scheme="dark")
    gui.configure_theme(theme="auto")
    expect(theme_setting(page)).to_contain_text("Auto")
    wait_for_scheme(page, "dark")
    choose_theme(page, "Light")
    reload(page)
    expect(theme_setting(page)).to_contain_text("Light")
    wait_for_scheme(page, "light")


def test_a_change_made_while_away_applies_on_the_next_visit(leika_server, gui, page):
    gui.configure_theme(theme="light")
    open_leika(page, leika_server.url)
    choose_theme(page, "Dark")
    wait_for_scheme(page, "dark")
    page.goto("about:blank")
    gui.configure_theme(theme="auto")
    page.emulate_media(color_scheme="light")
    open_leika(page, leika_server.url)
    expect(theme_setting(page)).to_contain_text("Auto")
    wait_for_scheme(page, "light")


def test_configuring_only_the_layout_leaves_the_viewers_theme(leika_server, gui, page):
    page.emulate_media(color_scheme="light")
    page.add_init_script(STORED_DARK)
    gui.configure_theme(control_layout="right")
    open_leika(page, leika_server.url)
    expect(page.get_by_test_id("control-panel")).to_have_attribute("data-leika-placement", "right")
    expect(theme_setting(page)).to_contain_text("Dark")
    wait_for_scheme(page, "dark")
