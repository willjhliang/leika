"""The browser's own settings, in the popout off the panel header's gear, and
the light/dark scheme they share with `configure_theme`. Each preference is
read from its effect on the live document."""

from __future__ import annotations

import re

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import CLIP, READY, box, open_leika, wait_for_scheme, wait_until

TRIGGER = "[data-leika-settings-trigger]"
PANE = "[data-leika-settings-pane]"
POPOVER = "[data-leika-settings-popover]"
STATUS = "[data-leika-connection-trigger]"


def open_settings(page: Page) -> Locator:
    page.locator(TRIGGER).click()
    expect(page.locator(TRIGGER)).to_have_attribute("aria-expanded", "true")
    expect(page.locator(POPOVER)).to_be_visible()
    # It zooms in; geometry is final once the scale is back to 1.
    page.wait_for_function(
        """selector => {
            const popup = document.querySelector(selector);
            const transform = popup && getComputedStyle(popup).transform;
            return transform === "none" || transform === "matrix(1, 0, 0, 1, 0, 0)";
        }""",
        arg=POPOVER,
    )
    return page.locator(f"{PANE}:visible")


def close_settings(page: Page) -> None:
    page.locator(TRIGGER).click()
    expect(page.locator(TRIGGER)).to_have_attribute("aria-expanded", "false")
    expect(page.locator(f"{PANE}:visible")).to_have_count(0)


def choose(page: Page, pane: Locator, setting: str, option: str) -> None:
    pane.locator(f"#leika-settings-{setting}").click()
    page.get_by_role("option", name=option, exact=True).click()


def css_variable(page: Page, name: str) -> str:
    return page.evaluate(
        "name => getComputedStyle(document.documentElement).getPropertyValue(name).trim()", name
    )


def test_settings_open_in_a_popout_off_the_gear_that_goes_with_the_connection(
    leika_server, gui, leika_page
):
    """The popout neither moves nor folds the panel under it, and lines up
    with the panel's folders."""
    with gui.add_folder("Controls"):
        gui.add_checkbox("Enabled", initial_value=True)
    checkbox = leika_page.get_by_role("checkbox", name="Enabled", exact=True)
    expect(checkbox).to_be_visible()
    # Let the folder's opening animation finish before taking the baseline.
    leika_page.locator('[data-leika-section] [data-slot="accordion-content"]').evaluate(
        """async element => {
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
            await Promise.all(element.getAnimations().map(a => a.finished.catch(() => {})));
        }"""
    )
    panel = leika_page.get_by_test_id("control-panel")
    before_panel, before_checkbox = box(panel), box(checkbox)
    assert leika_page.locator(PANE).count() == 0

    pane = open_settings(leika_page)
    after_panel = box(panel)
    for key in ("x", "y", "height"):
        assert abs(after_panel[key] - before_panel[key]) < 1
    assert abs(box(checkbox)["y"] - before_checkbox["y"]) < 1
    popover = leika_page.locator(POPOVER)
    expect(popover.get_by_text("Settings", exact=True)).to_be_visible()
    popout, folder = box(popover), box(leika_page.locator("[data-leika-section]"))
    assert abs(popout["x"] - folder["x"]) < 1.0, (popout, folder)
    assert abs(popout["x"] + popout["width"] - folder["x"] - folder["width"]) < 1.0, (
        popout,
        folder,
    )
    # Portaled out of the panel, on its own surface.
    expect(popover).to_have_attribute("data-slot", "popover-content")
    assert pane.evaluate("""pane => pane.closest('[data-testid="control-panel"]') === null""")
    expect(popover).not_to_have_css("background-color", "rgba(0, 0, 0, 0)")
    close_settings(leika_page)
    assert leika_page.locator(PANE).count() == 0

    trigger = leika_page.locator(TRIGGER)
    open_settings(leika_page)
    leika_server.stop()
    expect(trigger).to_be_disabled(timeout=15_000)
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(leika_page.locator(f"{PANE}:visible")).to_have_count(0)
    trigger.click(force=True)
    expect(leika_page.locator(f"{PANE}:visible")).to_have_count(0)


def test_the_gear_and_status_reach_the_docked_and_mobile_chromes(leika_server, gui, page):
    """Docked right, the gear follows the connection status; on the phone both sit beside
    the sheet's fold button, and opening either does not fold the sheet."""
    gui.configure_theme(control_layout="right")
    gui.add_checkbox("Enabled", initial_value=True)
    open_leika(page, leika_server.url)
    expect(page.get_by_test_id("control-panel")).to_have_attribute("data-leika-placement", "right")
    expect(page.locator(TRIGGER)).to_be_visible()
    # One read for both edges: the header re-renders as the connection settles.
    cluster = page.evaluate(
        """([gear, status]) => ({
            gearLeft: document.querySelector(gear).getBoundingClientRect().left,
            statusRight: document.querySelector(status).getBoundingClientRect().right,
        })""",
        [TRIGGER, STATUS],
    )
    assert cluster["statusRight"] <= cluster["gearLeft"] + 0.5, cluster
    open_settings(page)
    close_settings(page)

    page.set_viewport_size({"width": 420, "height": 700})
    handle = page.locator("[data-leika-bottom-panel-handle]")
    expect(handle).to_have_attribute("aria-expanded", "true")
    header = page.locator("[data-leika-bottom-panel] [data-leika-panel-header]")
    fold = box(handle)
    for trigger in (TRIGGER, STATUS):
        expect(page.locator(trigger)).to_have_count(1)
        bounds = box(header.locator(trigger))
        assert bounds["x"] + bounds["width"] <= fold["x"] + 0.5, (trigger, bounds, fold)
        middle = bounds["y"] + bounds["height"] / 2
        assert middle == pytest.approx(fold["y"] + fold["height"] / 2, abs=0.5), trigger
    open_settings(page)
    expect(handle).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_role("checkbox", name="Enabled")).to_be_visible()
    close_settings(page)
    page.locator(STATUS).click()
    latency = page.locator("[data-leika-connection-popover] [data-leika-connection-row]")
    expect(latency.filter(has_text=re.compile("^Latency"))).to_contain_text("ms", timeout=10_000)
    expect(handle).to_have_attribute("aria-expanded", "true")


def test_content_fit_and_pane_titles_apply_to_every_pane(leika_server, leika_page):
    """Content fit applies to image and video panes that did not ask for one.
    Titles, off by default, overlay each pane's content and show only while the
    pointer is over their pane or keyboard focus is inside them; on, they always
    show, still over the content."""
    row = leika_server.panes.add_row()
    row.add_image(np.zeros((24, 32, 3), dtype=np.uint8), pane_id="left", title="Left")
    pinned = row.add_image(
        np.full((24, 32, 3), 255, dtype=np.uint8), pane_id="right", title="Right", fit="fill"
    )
    video = row.add_video(CLIP, pane_id="video", title="Video", autoplay=False)
    free_image = leika_page.locator('[data-viewport-pane-content="left"] img')
    pinned_image = leika_page.locator('[data-viewport-pane-content="right"] img')
    player = leika_page.locator('[data-viewport-pane-content="video"] video')
    # The default is Fit, CSS `contain`; Python's "fill" is CSS `cover`.
    expect(free_image).to_have_css("object-fit", "contain")
    expect(player).to_have_css("object-fit", "contain")
    expect(pinned_image).to_have_css("object-fit", "cover")
    choose(leika_page, open_settings(leika_page), "content-fit", "Stretch")
    close_settings(leika_page)
    expect(free_image).to_have_css("object-fit", "fill")
    expect(player).to_have_css("object-fit", "fill")
    expect(pinned_image).to_have_css("object-fit", "cover")
    pinned.fit = None
    video.fit = "fill"
    expect(pinned_image).to_have_css("object-fit", "fill")
    expect(player).to_have_css("object-fit", "cover")
    stored = leika_page.evaluate("() => localStorage.getItem('leika.settings.v4')")
    assert '"contentFit":"stretch"' in stored

    hovered = leika_page.locator('[data-viewport-pane-title="left"]')
    other = leika_page.locator('[data-viewport-pane-title="right"]')
    pane = box(leika_page.locator('[data-viewport-pane="left"]'))
    body_point = (pane["x"] + pane["width"] / 2, pane["y"] + pane["height"] / 2)
    other_pane = box(leika_page.locator('[data-viewport-pane="right"]'))
    other_point = (
        other_pane["x"] + other_pane["width"] / 2,
        other_pane["y"] + other_pane["height"] / 2,
    )

    def content_top() -> float:
        return box(leika_page.locator('[data-viewport-pane-content="left"]'))["y"]

    def toggle_titles() -> None:
        open_settings(leika_page).get_by_role("switch", name="Pane titles").click()
        close_settings(leika_page)
        leika_page.mouse.move(*other_point)

    # Off by default: headers overlay the content, and the pane under the
    # pointer reveals its own.
    leika_page.mouse.move(*other_point)
    expect(hovered).to_have_css("opacity", "0")
    expect(other).to_have_css("opacity", "1")
    assert abs(content_top() - pane["y"]) < 1
    titles_switch = open_settings(leika_page).get_by_role("switch", name="Pane titles")
    expect(titles_switch).to_have_attribute("aria-checked", "false")
    close_settings(leika_page)
    leika_page.mouse.move(*body_point)
    expect(hovered).to_have_css("opacity", "1")
    expect(other).to_have_css("opacity", "0")
    # A click's focus does not hold the header open; keyboard focus does.
    leika_page.locator('[data-viewport-pane-handle="left"]').click()
    leika_page.mouse.move(*other_point)
    expect(hovered).to_have_css("opacity", "0")
    leika_page.keyboard.press("Tab")
    expect(hovered).to_have_css("opacity", "1")

    # On, every title shows, and still overlays its content.
    toggle_titles()
    expect(hovered).to_have_css("opacity", "1")
    expect(other).to_have_css("opacity", "1")
    assert abs(content_top() - pane["y"]) < 1
    assert abs(box(hovered)["y"] - pane["y"]) < 1

    toggle_titles()
    expect(hovered).to_have_css("opacity", "0")
    expect(other).to_have_css("opacity", "1")


def srgb(page: Page, color: str) -> list[int]:
    """A CSS color's sRGB bytes, however it is written."""
    return page.evaluate(
        """color => {
            const context = document.createElement("canvas").getContext("2d");
            context.fillStyle = color;
            context.fillRect(0, 0, 1, 1);
            return [...context.getImageData(0, 0, 1, 1).data];
        }""",
        color,
    )


def test_accent_color_repaints_the_controls_that_use_it(gui, leika_page):
    """Controls follow the accent through `--primary` and their foreground
    follows its luminance. Until one is chosen, the swatch shows the theme's
    own accent in either scheme. The reset restores it, and stays inside a
    panel at its 220px minimum."""
    gui.add_checkbox("Enabled", initial_value=True)
    checkbox = leika_page.get_by_role("checkbox", name="Enabled")
    expect(checkbox).to_be_visible()
    stock_fill = checkbox.evaluate("e => getComputedStyle(e).backgroundColor")

    pane = open_settings(leika_page)
    swatch = pane.locator("#leika-settings-accent")
    expect(swatch).to_contain_text("Default")
    expect(swatch).to_have_attribute("data-leika-color-trigger", "true")

    def assert_swatch_is_the_theme_accent() -> None:
        def color() -> str:
            return swatch.locator("span").first.evaluate("e => getComputedStyle(e).backgroundColor")

        wait_until(lambda: srgb(leika_page, color()) == srgb(leika_page, stock_fill))

    for scheme in ("Dark", "Light"):
        choose(leika_page, pane, "theme", scheme)
        wait_for_scheme(leika_page, scheme.lower())
        stock_fill = checkbox.evaluate("e => getComputedStyle(e).backgroundColor")
        assert_swatch_is_the_theme_accent()
    swatch.click()
    output = leika_page.locator("[data-leika-color-popover]:visible [data-leika-color-output]")
    for hex_color, rgb, foreground in (
        ("#3478F6", "rgb(52, 120, 246)", None),
        ("#FFF3B0", "rgb(255, 243, 176)", "oklch(0.205 0 0)"),
        ("#1A237E", "rgb(26, 35, 126)", "oklch(0.985 0 0)"),
    ):
        output.first.fill(hex_color)
        output.first.press("Enter")
        expect(swatch).to_contain_text(rgb)
        expect(checkbox).to_have_css("background-color", rgb)
        assert css_variable(leika_page, "--primary") == rgb
        if foreground is not None:
            assert css_variable(leika_page, "--primary-foreground") == foreground
    leika_page.keyboard.press("Escape")

    leika_page.get_by_test_id("control-panel").evaluate("el => (el.style.width = '220px')")
    reset = pane.locator("[data-leika-color-reset]")
    expect(reset).to_be_visible()
    reset_box, pane_box = box(reset), box(pane)
    assert reset_box["x"] + reset_box["width"] <= pane_box["x"] + pane_box["width"] + 0.5
    reset.click()
    expect(swatch).to_contain_text("Default")
    expect(checkbox).to_have_css("background-color", stock_fill)
    assert_swatch_is_the_theme_accent()


def test_pane_style_switches_persists_and_shortens_the_shell_pills(leika_server, page):
    """Compact survives a reload, and shortens the panel header and every
    shell pill and round button: the header's and a folder's title alike."""
    leika_server.pages.add("Analysis", page_id="analysis")
    with leika_server.gui.add_folder("Inputs"):
        leika_server.gui.add_checkbox("Animate", initial_value=True)
    open_leika(page, leika_server.url)
    header = page.get_by_test_id("control-panel-handle")
    controls = [
        page.locator("[data-leika-page-menu]"),
        page.locator("[data-leika-connection-trigger]"),
        page.get_by_role("button", name="Settings", exact=True),
        page.locator("[data-leika-section-trigger]"),
    ]
    comfortable_header = box(header)["height"]
    comfortable = [box(control)["height"] for control in controls]
    assert len(set(comfortable)) == 1, comfortable

    pane = open_settings(page)
    style = pane.locator("#leika-settings-pane-style")
    expect(style).to_contain_text("Comfortable")
    choose(page, pane, "pane-style", "Compact")
    expect(style).to_contain_text("Compact")
    close_settings(page)

    def assert_compact() -> None:
        wait_until(lambda: box(header)["height"] < comfortable_header)
        heights = [box(control)["height"] for control in controls]
        assert all(short < tall for short, tall in zip(heights, comfortable)), heights
        assert len(set(heights)) == 1, heights

    assert_compact()
    page.reload()
    page.wait_for_selector(READY)
    assert_compact()
    expect(open_settings(page).locator("#leika-settings-pane-style")).to_contain_text("Compact")


def test_the_scheme_follows_the_browser_until_the_viewer_chooses(leika_server, page):
    """Unconfigured, the scheme tracks the OS live. A scheme chosen in the
    settings, even the one already in force, overrides it, survives a reload,
    and tints the browser chrome."""

    def chrome_color() -> str:
        # `theme-color`, once it matches the window chrome's `--background`.
        return page.wait_for_function(
            """() => {
                const meta = document.querySelector('meta[name="theme-color"]').content;
                const surface = getComputedStyle(document.documentElement)
                    .getPropertyValue("--background").trim();
                return meta === surface && meta;
            }"""
        ).json_value()

    page.emulate_media(color_scheme="dark")
    open_leika(page, leika_server.url)
    wait_for_scheme(page, "dark")
    page.emulate_media(color_scheme="light")
    wait_for_scheme(page, "light")
    light = chrome_color()

    pane = open_settings(page)
    choose(page, pane, "theme", "Light")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(250)
    wait_for_scheme(page, "light")
    # Under a light OS, only the choice can give dark: the chrome follows it
    # (no `prefers-color-scheme` media query would), and so does a reload.
    page.emulate_media(color_scheme="light")
    choose(page, pane, "theme", "Dark")
    wait_for_scheme(page, "dark")
    assert chrome_color() != light
    page.reload()
    page.wait_for_selector(READY)
    wait_for_scheme(page, "dark")


@pytest.mark.parametrize("theme", [None, "auto", "light", "dark"])
def test_the_api_sets_the_scheme_until_the_viewer_chooses_again(leika_server, gui, page, theme):
    """Every `configure_theme` call applies, even after the viewer changed
    the scheme. An explicit theme overrides the OS, a stored choice and a
    stale `?darkMode` bookmark, and the viewer's Auto hands the scheme back to
    the OS live."""
    prefers = "dark" if theme == "light" else "light"
    expected = theme if theme in ("light", "dark") else prefers
    label = (theme or "auto").title()
    gui.configure_theme(theme=theme)
    page.emulate_media(color_scheme=prefers)
    query = ""
    if theme == "light":
        page.add_init_script(
            "localStorage.setItem('leika.settings.v4', JSON.stringify({darkMode: true}))"
        )
        query = "?darkMode"
    open_leika(page, leika_server.url + query)
    pane = open_settings(page)
    selection = pane.get_by_role("combobox", name="Theme", exact=True)
    expect(selection).to_contain_text(label)
    wait_for_scheme(page, expected)

    alternate = "Light" if expected == "dark" else "Dark"
    for _ in range(2):
        choose(page, pane, "theme", alternate)
        wait_for_scheme(page, alternate.lower())
        gui.configure_theme(theme=theme)
        expect(selection).to_contain_text(label)
        wait_for_scheme(page, expected)

    choose(page, pane, "theme", "Auto")
    wait_for_scheme(page, prefers)
    flipped = "dark" if prefers == "light" else "light"
    page.emulate_media(color_scheme=flipped)
    wait_for_scheme(page, flipped)
