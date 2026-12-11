"""The browser's own settings, in the popout off the panel header's gear.

The assertions read each preference's effect out of the live document rather
than trusting the control that set it.
"""

from __future__ import annotations

import numpy as np
from playwright.sync_api import Locator, Page, expect

import leika

from .utils import box

TRIGGER = "[data-leika-settings-trigger]"
PANE = "[data-leika-settings-pane]"
POPOVER = "[data-leika-settings-popover]"


def open_settings(page: Page) -> Locator:
    page.locator(TRIGGER).click()
    expect(page.locator(TRIGGER)).to_have_attribute("aria-expanded", "true")
    popover = page.locator(POPOVER)
    expect(popover).to_be_visible(timeout=5_000)
    # It zooms in; geometry is final once the scale is back to 1.
    page.wait_for_function(
        """selector => {
            const popup = document.querySelector(selector);
            if (popup === null) return false;
            const transform = getComputedStyle(popup).transform;
            return transform === "none" || transform === "matrix(1, 0, 0, 1, 0, 0)";
        }""",
        arg=POPOVER,
        timeout=5_000,
    )
    return page.locator(f"{PANE}:visible")


def close_settings(page: Page) -> None:
    page.locator(TRIGGER).click()
    expect(page.locator(TRIGGER)).to_have_attribute("aria-expanded", "false")
    expect(page.locator(f"{PANE}:visible")).to_have_count(0, timeout=5_000)


def is_dark(page: Page) -> bool:
    return page.evaluate("() => document.documentElement.classList.contains('dark')")


def css_variable(page: Page, name: str) -> str:
    return page.evaluate(
        "name => getComputedStyle(document.documentElement).getPropertyValue(name).trim()",
        name,
    )


def test_settings_open_in_a_popout_off_the_gear(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """The popout leaves the panel underneath as it was, and opening it neither
    drags nor folds the panel whose header the gear sits in."""
    with leika_server.gui.add_folder("Controls"):
        leika_server.gui.add_checkbox("Enabled", initial_value=True)
    checkbox = leika_page.get_by_role("checkbox", name="Enabled", exact=True)
    expect(checkbox).to_be_visible(timeout=5_000)

    # Let the folder's opening animation finish before taking the baseline.
    folder_contents = leika_page.locator(
        '[data-leika-section="folder"] [data-slot="accordion-content"]'
    )
    folder_contents.evaluate(
        """async element => {
            const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
            await frame();
            await frame();
            await Promise.all(
                element.getAnimations().map(animation =>
                    animation.finished.catch(() => undefined),
                ),
            );
        }"""
    )

    panel = leika_page.get_by_test_id("control-panel")
    before_panel = panel.bounding_box()
    before_checkbox = checkbox.bounding_box()
    assert before_panel is not None and before_checkbox is not None
    # No settings markup at all until it is asked for.
    assert leika_page.locator(PANE).count() == 0

    pane = open_settings(leika_page)

    after_panel = panel.bounding_box()
    after_checkbox = checkbox.bounding_box()
    assert after_panel is not None and after_checkbox is not None
    assert abs(after_panel["x"] - before_panel["x"]) < 1
    assert abs(after_panel["y"] - before_panel["y"]) < 1
    assert abs(after_panel["height"] - before_panel["height"]) < 1
    assert abs(after_checkbox["y"] - before_checkbox["y"]) < 1
    expect(checkbox).to_be_visible()
    expect(leika_page.locator(POPOVER).get_by_text("Settings", exact=True)).to_be_visible()

    # It lines up with the panel's rows on both sides.
    popout_box = leika_page.locator(POPOVER).bounding_box()
    row_box = leika_page.locator("[data-leika-gui-row]").first.bounding_box()
    assert popout_box is not None and row_box is not None
    assert abs((popout_box["x"] + popout_box["width"]) - (row_box["x"] + row_box["width"])) < 1.0, (
        popout_box,
        row_box,
    )
    assert abs(popout_box["x"] - row_box["x"]) < 1.0, (popout_box, row_box)

    # Portaled out of the panel, on its own surface.
    popover = leika_page.locator(POPOVER)
    expect(popover).to_have_attribute("data-slot", "popover-content")
    assert pane.evaluate("""pane => pane.closest('[data-testid="control-panel"]') === null""")
    surfaces = popover.evaluate(
        """popup => ({
            popover: getComputedStyle(popup).backgroundColor,
            panel: getComputedStyle(
                document.querySelector('[data-testid="control-panel"]'),
            ).backgroundColor,
        })"""
    )
    assert surfaces["popover"] != "rgba(0, 0, 0, 0)", surfaces

    close_settings(leika_page)
    assert leika_page.locator(PANE).count() == 0
    assert page_errors == []


def test_the_gear_goes_with_the_connection(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """A disconnected page disables the gear and closes an open popout."""
    trigger = leika_page.locator(TRIGGER)
    expect(trigger).to_be_enabled(timeout=5_000)
    open_settings(leika_page)

    leika_server.stop()

    expect(trigger).to_be_disabled(timeout=15_000)
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(leika_page.locator(f"{PANE}:visible")).to_have_count(0)
    trigger.click(force=True)
    expect(leika_page.locator(f"{PANE}:visible")).to_have_count(0)
    assert page_errors == []


def test_the_gear_reaches_the_docked_and_mobile_chromes(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """Docked right, the gear follows the badge; on the phone it sits beside
    the sheet's fold button, not inside it."""
    leika_server.gui.configure_theme(control_layout="right")
    leika_server.gui.add_checkbox("Enabled", initial_value=True)
    page.goto(leika_server.url)
    page.wait_for_selector("[data-viewport-workspace]", timeout=15_000)
    page.wait_for_function(
        "() => !document.body.innerText.includes('Connecting...')", timeout=15_000
    )
    expect(page.get_by_test_id("control-panel")).to_have_attribute(
        "data-leika-placement", "right", timeout=5_000
    )

    expect(page.locator(TRIGGER)).to_be_visible(timeout=5_000)
    # One read for both edges: the header re-renders as the connection settles.
    cluster = page.evaluate(
        """(trigger) => {
            const gear = document.querySelector(trigger);
            const pill = document.querySelector("[data-leika-connection-trigger]");
            if (gear === null || pill === null) return null;
            return {
                gearLeft: gear.getBoundingClientRect().left,
                pillRight: pill.getBoundingClientRect().right,
            };
        }""",
        TRIGGER,
    )
    assert cluster is not None
    assert cluster["pillRight"] <= cluster["gearLeft"] + 0.5, cluster
    open_settings(page)
    close_settings(page)

    # Opening the gear does not fold the sheet.
    page.set_viewport_size({"width": 420, "height": 700})
    handle = page.locator("[data-leika-bottom-panel-handle]")
    expect(handle).to_have_attribute("aria-expanded", "true", timeout=5_000)
    expect(page.locator(TRIGGER)).to_have_count(1)
    assert handle.locator(TRIGGER).count() == 0

    open_settings(page)
    expect(handle).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_role("checkbox", name="Enabled")).to_be_visible()
    assert page_errors == []


def choose_theme(page: Page, pane: Locator, name: str) -> None:
    """Pick one of Auto, Light or Dark from the Theme dropdown."""
    pane.locator("#leika-settings-theme").click()
    page.get_by_role("option", name=name, exact=True).click()


def test_a_scheme_choice_survives_a_reload(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    del leika_server
    was_dark = is_dark(leika_page)
    choose_theme(leika_page, open_settings(leika_page), "Light" if was_dark else "Dark")
    leika_page.wait_for_function(
        "was => document.documentElement.classList.contains('dark') !== was",
        arg=was_dark,
    )

    leika_page.reload()
    leika_page.wait_for_selector("[data-viewport-workspace]", timeout=15_000)
    leika_page.wait_for_function(
        "was => document.documentElement.classList.contains('dark') !== was",
        arg=was_dark,
        timeout=15_000,
    )
    assert page_errors == []


def test_pane_titles_pin_above_the_content_or_reveal_over_the_bar(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """On by default, each pane header is a row above its content. Off, a
    header overlays its content and shows only while the pointer is on its own
    strip or keyboard focus is inside it."""
    row = leika_server.panes.add_row()
    row.add_image(np.zeros((24, 32, 3), dtype=np.uint8), pane_id="left", title="Left")
    row.add_image(np.full((24, 32, 3), 255, dtype=np.uint8), pane_id="right", title="Right")
    hovered = leika_page.locator('[data-viewport-pane-title="left"]')
    other = leika_page.locator('[data-viewport-pane-title="right"]')
    expect(hovered).to_have_count(1, timeout=5_000)
    pane_box = box(leika_page, '[data-viewport-pane="left"]')
    bar_point = (pane_box["x"] + 40, pane_box["y"] + 8)
    body_point = (
        pane_box["x"] + pane_box["width"] / 2,
        pane_box["y"] + pane_box["height"] / 2,
    )

    leika_page.mouse.move(*body_point)
    expect(hovered).to_have_css("opacity", "1")
    expect(other).to_have_css("opacity", "1")
    bar = box(leika_page, '[data-viewport-pane-title="left"]')
    content = box(leika_page, '[data-viewport-pane-content="left"]')
    assert abs(content["y"] - (bar["y"] + bar["height"])) < 1

    settings = open_settings(leika_page)
    switch = settings.get_by_role("switch", name="Pane titles")
    expect(switch).to_have_attribute("aria-checked", "true")
    switch.click()
    close_settings(leika_page)
    leika_page.mouse.move(*body_point)
    expect(hovered).to_have_css("opacity", "0")
    expect(other).to_have_css("opacity", "0")
    # Hidden, the header overlays the content instead.
    content = box(leika_page, '[data-viewport-pane-content="left"]')
    assert abs(content["y"] - pane_box["y"]) < 1

    # A pointer on the header's strip reveals that pane's header alone.
    leika_page.mouse.move(*bar_point)
    expect(hovered).to_have_css("opacity", "1")
    expect(other).to_have_css("opacity", "0")

    # A click's focus does not hold the header open once the pointer leaves;
    # keyboard focus within it does.
    leika_page.locator('[data-viewport-pane-handle="left"]').click()
    leika_page.mouse.move(*body_point)
    expect(hovered).to_have_css("opacity", "0")
    leika_page.keyboard.press("Tab")
    expect(hovered).to_have_css("opacity", "1")

    settings = open_settings(leika_page)
    settings.get_by_role("switch", name="Pane titles").click()
    close_settings(leika_page)
    leika_page.mouse.move(*body_point)
    expect(hovered).to_have_css("opacity", "1")
    expect(other).to_have_css("opacity", "1")
    assert page_errors == []


def test_accent_color_repaints_the_controls_that_use_it(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """Controls follow the accent through `--primary`, and the reset puts the
    theme's accent back."""
    leika_server.gui.add_checkbox("Enabled", initial_value=True)
    checkbox = leika_page.get_by_role("checkbox", name="Enabled")
    expect(checkbox).to_be_visible(timeout=5_000)
    stock_fill = checkbox.evaluate("e => getComputedStyle(e).backgroundColor")

    pane = open_settings(leika_page)
    swatch = pane.locator("#leika-settings-accent")
    expect(swatch).to_contain_text("Default")
    # The GUI's own color picker.
    expect(swatch).to_have_attribute("data-leika-color-trigger", "true")
    swatch.click()
    picker = leika_page.locator("[data-leika-color-popover]:visible")
    expect(picker).to_be_visible(timeout=5_000)
    output = picker.locator("[data-leika-color-output]").first
    expect(output).to_be_visible(timeout=5_000)
    output.fill("#3478F6")
    output.press("Enter")

    expect(swatch).to_contain_text("rgb(52, 120, 246)")
    assert css_variable(leika_page, "--primary") == "rgb(52, 120, 246)"
    expect(checkbox).to_have_css("background-color", "rgb(52, 120, 246)")

    # The foreground follows the accent's luminance.
    output.fill("#FFF3B0")
    output.press("Enter")
    expect(checkbox).to_have_css("background-color", "rgb(255, 243, 176)")
    assert css_variable(leika_page, "--primary-foreground") == "oklch(0.205 0 0)"

    output.fill("#1A237E")
    output.press("Enter")
    expect(checkbox).to_have_css("background-color", "rgb(26, 35, 126)")
    assert css_variable(leika_page, "--primary-foreground") == "oklch(0.985 0 0)"

    leika_page.keyboard.press("Escape")
    pane.locator("[data-leika-color-reset]").click()
    expect(swatch).to_contain_text("Default")
    expect(checkbox).to_have_css("background-color", stock_fill)
    assert page_errors == []


def test_image_fit_applies_to_panes_that_did_not_ask_for_one(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """The setting is a default: a pane Python gave a `fit` keeps it."""
    row = leika_server.panes.add_row()
    row.add_image(np.zeros((24, 32, 3), dtype=np.uint8), pane_id="free", title="Free")
    pinned_handle = row.add_image(
        np.full((24, 32, 3), 255, dtype=np.uint8),
        pane_id="pinned",
        title="Pinned",
        fit="fill",
    )
    free = leika_page.locator('[data-viewport-pane-content="free"] img')
    pinned = leika_page.locator('[data-viewport-pane-content="pinned"] img')
    expect(free).to_be_visible(timeout=5_000)

    # The default setting is Fit, which the browser applies as `contain`.
    expect(free).to_have_css("object-fit", "contain")
    expect(pinned).to_have_css("object-fit", "cover")

    pane = open_settings(leika_page)
    pane.locator("#leika-settings-image-fit").click()
    # The menu says Stretch; CSS calls that one `fill`.
    leika_page.get_by_role("option", name="Stretch", exact=True).click()

    expect(free).to_have_css("object-fit", "fill")
    expect(pinned).to_have_css("object-fit", "cover")

    # Python can hand a pinned pane back to the viewer at any time.
    pinned_handle.fit = None
    expect(pinned).to_have_css("object-fit", "fill")

    stored = leika_page.evaluate("() => localStorage.getItem('leika.settings.v3')")
    assert '"imageFit":"stretch"' in stored
    assert page_errors == []


def test_the_header_button_opens_the_command_palette(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """The header offers the palette once the page has commands, and pressing
    it does not fold the panel."""
    button = leika_page.get_by_test_id("control-panel").locator(
        "[data-leika-command-palette-trigger]"
    )
    expect(button).to_have_count(0)

    leika_server.gui.add_command("Reset view", description="Recenter the workspace")

    expect(button).to_be_visible(timeout=5_000)
    expect(button).to_have_attribute("aria-label", "Command palette")
    button.click()

    palette = leika_page.locator("[data-leika-command-palette]")
    expect(palette).to_be_visible(timeout=5_000)
    expect(palette).to_contain_text("Reset view")
    expect(leika_page.locator("[data-leika-collapsed]")).to_have_count(0)
    assert page_errors == []


def test_pane_style_switches_persists_and_shortens_the_page_tabs(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """Compact survives a reload, and shortens the page tabs and the panel
    header beside them."""
    leika_server.pages.add("Analysis", page_id="analysis")
    page.goto(leika_server.url)
    page.wait_for_selector('[data-viewport-workspace][aria-busy="false"]', timeout=15_000)
    tabs = page.locator("[data-leika-page-tabs]")
    expect(tabs).to_be_visible(timeout=5_000)
    comfortable = box(page, "[data-leika-page-tabs]")["height"]
    comfortable_tab = page.get_by_role("tab", name="Main", exact=True).bounding_box()
    assert comfortable_tab is not None

    pane = open_settings(page)
    style = pane.locator("#leika-settings-pane-style")
    expect(style).to_contain_text("Comfortable")
    style.click()
    page.get_by_role("option", name="Compact", exact=True).click()
    expect(style).to_contain_text("Compact")
    close_settings(page)

    def compact_rows() -> None:
        page.wait_for_function(
            "height => document.querySelector('[data-leika-page-tabs]')"
            ".getBoundingClientRect().height < height",
            arg=comfortable,
            timeout=5_000,
        )
        compact = box(page, "[data-leika-page-tabs]")["height"]
        tab = page.get_by_role("tab", name="Main", exact=True).bounding_box()
        assert tab is not None
        assert tab["height"] < comfortable_tab["height"]
        # The docked panel's header keeps to the same row as the tabs.
        assert box(page, '[data-testid="control-panel-handle"]')["height"] == compact

    compact_rows()
    page.reload()
    page.wait_for_selector('[data-viewport-workspace][aria-busy="false"]', timeout=15_000)
    expect(tabs).to_be_visible(timeout=5_000)
    compact_rows()
    expect(open_settings(page).locator("#leika-settings-pane-style")).to_contain_text("Compact")
    assert page_errors == []


def test_the_accent_reset_stays_inside_a_panel_dragged_to_its_minimum(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """At the panel's 220px minimum, the accent trigger gives way rather than
    pushing its reset button off the panel."""
    pane = open_settings(leika_page)
    leika_page.get_by_test_id("control-panel").evaluate("el => (el.style.width = '220px')")

    accent = leika_page.locator("#leika-settings-accent")
    accent.click()
    picker = leika_page.locator("[data-leika-color-popover]:visible")
    expect(picker).to_be_visible(timeout=5_000)
    selection = picker.locator("[data-leika-color-selection]")
    bounds = selection.bounding_box()
    assert bounds is not None
    selection.click(position={"x": bounds["width"] - 12, "y": 12})
    selection.press("Escape")

    reset = leika_page.locator("[data-leika-color-reset]")
    expect(reset).to_be_visible(timeout=5_000)
    reset_box = reset.bounding_box()
    pane_box = pane.bounding_box()
    assert reset_box is not None and pane_box is not None
    assert reset_box["x"] + reset_box["width"] <= pane_box["x"] + pane_box["width"] + 0.5, (
        reset_box,
        pane_box,
    )
    assert page_errors == []


def _theme_color(page: Page) -> str:
    return page.evaluate("() => document.querySelector('meta[name=\"theme-color\"]').content")


def _window_chrome(page: Page) -> str:
    return page.evaluate(
        """() => getComputedStyle(document.documentElement)
             .getPropertyValue("--background").trim()"""
    )


def test_the_browser_chrome_is_tinted_like_the_window_chrome(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """`theme-color` follows the scheme in force, which a chosen Dark sets
    even while the OS asks for light."""
    page.emulate_media(color_scheme="light")
    page.goto(leika_server.url)
    page.wait_for_selector("[data-viewport-workspace]", timeout=15_000)
    page.wait_for_function(
        "() => !document.body.innerText.includes('Connecting...')", timeout=15_000
    )
    pane = open_settings(page)

    colors = []
    for scheme, dark in (("Dark", True), ("Light", False)):
        choose_theme(page, pane, scheme)
        page.wait_for_function(
            "dark => document.documentElement.classList.contains('dark') === dark",
            arg=dark,
        )
        surface = _window_chrome(page)
        page.wait_for_function(
            """surface => document.querySelector('meta[name="theme-color"]')
                 .content === surface""",
            arg=surface,
            timeout=5_000,
        )
        colors.append(_theme_color(page))
    # Two schemes that agreed would pass for a tag nobody updates.
    assert colors[0] != colors[1]
    assert page_errors == []
