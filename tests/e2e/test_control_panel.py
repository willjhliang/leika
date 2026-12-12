"""The desktop control panel: it docks left by default, floats, docks to
either edge, and resizes. Docked, it collapses into its edge; floating, to its
header. The viewer's arrangement is remembered;
`configure_theme(control_layout=...)` only sets where it starts."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import MARK, NO_SOCKET, Point, box, center, drag, open_leika, wait_until

# Conftest's viewport, and the panel's own width (ControlPanel/controlWidth.ts).
VIEWPORT_W = 960.0
VIEWPORT_H = 700.0
CONTROL_WIDTH_PX = 320.0
MIN_CONTROL_WIDTH_PX = 220.0
# Clear of both edge zones.
CANVAS: Point = (480.0, 360.0)
LEFT_EDGE: Point = (16.0, 300.0)
RIGHT_EDGE: Point = (VIEWPORT_W - 16.0, 300.0)
CLEAR = "rgba(0, 0, 0, 0)"


def open_app(page: Page, server, layout: str | None = "floating") -> None:
    """A workspace with a slider and a two-tab group, its panel starting at
    `layout`, or wherever the default puts it for None."""
    if layout is None:
        server.gui.configure_theme(theme="dark")
    else:
        server.gui.configure_theme(control_layout=layout, theme="dark")  # type: ignore[arg-type]
    server.gui.add_slider("Value", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    tabs = server.gui.add_tab_group()
    with tabs.add_tab("Alpha"):
        server.gui.add_text(None, "Alpha body", editable=False, markdown=True)
    with tabs.add_tab("Beta"):
        server.gui.add_text(None, "Beta body", editable=False, markdown=True)
    open_leika(page, server.url)
    expect(page.get_by_text("Alpha body", exact=True)).to_be_visible()
    expect(panel(page)).to_have_attribute("data-leika-placement", layout or "left")


def panel(page: Page) -> Locator:
    return page.get_by_test_id("control-panel")


def handle(page: Page) -> Locator:
    return page.get_by_test_id("control-panel-handle")


def canvas_x(page: Page) -> float:
    return box(page.locator("[data-viewport-workspace]"))["x"]


def surface(page: Page) -> dict[str, str]:
    """The panel's paint, beside the window chrome it is docked on."""
    return panel(page).evaluate(
        """panel => {
            const style = getComputedStyle(panel);
            return {
                background: style.backgroundColor,
                shadow: style.boxShadow,
                radius: style.borderTopLeftRadius,
                panelSurface: style.getPropertyValue("--leika-panel-surface").trim(),
                chrome: getComputedStyle(document.body).backgroundColor,
                card: getComputedStyle(document.documentElement)
                    .getPropertyValue("--card").trim(),
            };
        }"""
    )


def assert_docked_paint(page: Page) -> None:
    """Docked, the panel is painted on the window chrome, flat and square."""
    paint = surface(page)
    assert paint["background"] == paint["chrome"], paint
    assert paint["shadow"] == "none", paint
    assert paint["radius"] == "0px", paint
    # What the panel's contents hide things behind is the chrome it is on.
    assert paint["panelSurface"] != paint["card"], paint


def reveal_button(page: Page) -> Locator:
    return page.locator("[data-leika-panel-reveal]")


def expand_docked(page: Page, edge: Point) -> None:
    """Bring a docked panel back from the button its edge shows near the pointer."""
    page.mouse.move(*edge)
    reveal_button(page).click()
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")


def click_handle(page: Page) -> None:
    """One click on the header, clear of the previous click's double-click window."""
    if panel(page).get_attribute("data-leika-collapsed") == "true":
        panel(page).locator(MARK).hover()
    page.wait_for_timeout(450)
    panel(page).locator("[data-leika-panel-drag-space]").click()


@pytest.mark.parametrize("side", [None, "left", "right"])
def test_the_panel_docks_left_by_default_or_where_the_theme_puts_it(side, leika_server, page):
    """A Rex sidebar: full height, on the window chrome, with the canvas
    beside it. Toasts, anchored bottom-left, clear a panel docked there."""
    open_app(page, leika_server, side)
    docked = box(panel(page))
    assert docked["x"] == pytest.approx(VIEWPORT_W - CONTROL_WIDTH_PX if side == "right" else 0.0)
    assert docked["y"] == 0.0
    assert docked["width"] == pytest.approx(CONTROL_WIDTH_PX, abs=0.5)
    assert docked["height"] == pytest.approx(VIEWPORT_H, abs=0.5)
    canvas = box(page.locator("[data-viewport-workspace]"))
    assert canvas["x"] == pytest.approx(0.0 if side == "right" else CONTROL_WIDTH_PX, abs=0.5)
    assert canvas["width"] == pytest.approx(VIEWPORT_W - CONTROL_WIDTH_PX, abs=0.5)
    assert_docked_paint(page)
    # The header row keeps the same margin above it as beside it.
    row = box(panel(page).locator("[data-leika-panel-header]"))
    assert row["y"] - docked["y"] == pytest.approx(row["x"] - docked["x"], abs=0.5)
    if side == "left":
        leika_server.gui.add_notification("Export finished", auto_close_seconds=None)
        toast = page.locator('[data-slot="toast"]')
        expect(toast).to_be_visible()
        assert box(toast)["x"] >= docked["x"] + docked["width"] - 1.0


def test_the_header_drags_the_panel_to_float_or_dock_on_either_edge(leika_server, page):
    open_app(page, leika_server)
    floating = box(panel(page))
    assert floating["x"] + floating["width"] == pytest.approx(VIEWPORT_W - 15.0, abs=0.5)
    assert floating["y"] == pytest.approx(15.0, abs=0.5)
    assert box(page.locator("[data-viewport-workspace]"))["width"] == pytest.approx(VIEWPORT_W)
    # Floating, it is a window raised off the canvas, on the card surface.
    paint = surface(page)
    assert paint["background"] != paint["chrome"], paint
    assert paint["shadow"] != "none", paint
    assert paint["radius"] != "0px", paint
    assert paint["panelSurface"] == paint["card"], paint
    # A theme change moves the panel until the viewer moves it.
    for layout in ("left", "floating"):
        leika_server.gui.configure_theme(control_layout=layout, theme="dark")
        expect(panel(page)).to_have_attribute("data-leika-placement", layout)

    # Carried toward an edge, a rounded slot shows where it will dock.
    page.mouse.move(*center(handle(page)))
    page.mouse.down()
    page.mouse.move(*CANVAS, steps=6)
    page.mouse.move(*LEFT_EDGE, steps=6)
    preview = page.locator('[data-leika-dock-preview="left"]')
    expect(preview).to_be_visible()
    expect(preview).not_to_have_css("border-radius", "0px")
    page.mouse.up()
    expect(preview).to_have_count(0)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    docked = box(panel(page))
    assert (docked["x"], docked["y"]) == (0.0, 0.0)
    assert docked["height"] == pytest.approx(VIEWPORT_H, abs=0.5)
    assert canvas_x(page) == pytest.approx(CONTROL_WIDTH_PX, abs=0.5)
    assert_docked_paint(page)
    # Escape abandons a drag.
    drag(page, center(handle(page)), CANVAS, RIGHT_EDGE, cancel=True)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    assert canvas_x(page) == pytest.approx(CONTROL_WIDTH_PX, abs=0.5)

    # Out onto the canvas it floats again, under the cursor that carried it.
    drag(page, center(handle(page)), (500.0, 250.0), (620.0, 260.0))
    expect(panel(page)).to_have_attribute("data-leika-placement", "floating")
    moved = box(panel(page))
    assert moved["x"] < 620.0 < moved["x"] + moved["width"]
    assert canvas_x(page) == pytest.approx(0.0, abs=0.5)

    drag(page, center(handle(page)), CANVAS, RIGHT_EDGE)
    expect(panel(page)).to_have_attribute("data-leika-placement", "right")
    canvas = box(page.locator("[data-viewport-workspace]"))
    assert canvas["x"] == pytest.approx(0.0, abs=0.5)
    assert canvas["width"] == pytest.approx(VIEWPORT_W - CONTROL_WIDTH_PX, abs=0.5)
    # Once the viewer has placed it, the viewer's arrangement wins.
    leika_server.gui.configure_theme(control_layout="left", theme="dark")
    page.wait_for_timeout(400)
    expect(panel(page)).to_have_attribute("data-leika-placement", "right")


def test_the_side_edges_resize_the_width(leika_server, page):
    open_app(page, leika_server)
    before = box(panel(page))
    grip = center(page.get_by_test_id("control-panel-resize-left"))
    drag(page, grip, (grip[0] - 60.0, grip[1]))
    after = box(panel(page))
    assert after["width"] == pytest.approx(before["width"] + 60.0, abs=1.0)
    # The right edge holds still.
    assert after["x"] + after["width"] == pytest.approx(before["x"] + before["width"], abs=1.0)

    # Docked left, the inner edge resizes, the canvas follows, and the minimum holds.
    drag(page, center(handle(page)), CANVAS, LEFT_EDGE)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    expect(page.get_by_test_id("control-panel-resize-left")).to_have_count(0)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (grip[0] + 40.0, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(after["width"] + 40.0, abs=1.0)
    assert canvas_x(page) == pytest.approx(box(panel(page))["width"], abs=0.5)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (150.0, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(MIN_CONTROL_WIDTH_PX, abs=1.0)

    # Dragged well past its narrowest, a docked panel collapses into its edge,
    # unless the same drag comes back out or is cancelled; it returns at the
    # width it had.
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (60.0, grip[1]), (300.0, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(300.0, abs=1.0)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (60.0, grip[1]), cancel=True)
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    drag(page, grip, (60.0, grip[1]))
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(panel(page)).to_be_hidden()
    assert canvas_x(page) == pytest.approx(0.0, abs=0.5)
    expand_docked(page, LEFT_EDGE)
    assert box(panel(page))["width"] == pytest.approx(300.0, abs=1.0)


def test_the_side_edges_resize_from_the_keyboard(leika_server, page):
    """Focused, an edge is a separator that the arrow keys move, Shift by four
    steps, within a drag's limits. Docked, a step narrower than the narrowest
    collapses the panel into its edge and hands focus to the edge's button."""
    open_app(page, leika_server)
    expect(page.get_by_role("separator", name="Resize controls")).to_have_count(2)
    left = page.get_by_test_id("control-panel-resize-left")
    right = page.get_by_test_id("control-panel-resize-right")

    def width() -> float:
        return box(panel(page))["width"]

    before = box(panel(page))
    left.focus()
    page.keyboard.press("ArrowLeft")
    wait_until(lambda: width() == before["width"] + 16)
    page.keyboard.press("Shift+ArrowLeft")
    wait_until(lambda: width() == before["width"] + 80)
    expect(left).to_have_attribute("aria-valuenow", str(int(before["width"] + 80)))
    expect(left.locator("span")).to_have_css("opacity", "1")
    # The other edge holds still.
    after = box(panel(page))
    assert after["x"] + after["width"] == pytest.approx(before["x"] + before["width"], abs=0.5)
    right.focus()
    page.keyboard.press("Shift+ArrowLeft")
    wait_until(lambda: width() == before["width"] + 16)
    assert box(panel(page))["x"] == pytest.approx(after["x"], abs=0.5)

    drag(page, center(handle(page)), CANVAS, LEFT_EDGE)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    right.focus()
    page.keyboard.press("Shift+ArrowRight")
    wait_until(lambda: width() == before["width"] + 80)
    assert canvas_x(page) == pytest.approx(width(), abs=0.5)
    while width() > MIN_CONTROL_WIDTH_PX:
        page.keyboard.press("ArrowLeft")
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    page.keyboard.press("ArrowLeft")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(reveal_button(page)).to_be_focused()
    page.keyboard.press("Enter")
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    assert width() == pytest.approx(MIN_CONTROL_WIDTH_PX, abs=0.5)


def test_a_header_click_collapses_and_a_double_click_sends_it_home(leika_server, page):
    open_app(page, leika_server)
    home = box(panel(page))
    body = page.locator("[data-leika-generated-gui]")

    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(body).to_be_hidden()
    assert box(panel(page))["height"] < home["height"]
    click_handle(page)
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    expect(body).to_be_visible()
    # From the keyboard, the header's empty surface is the toggle.
    fold = panel(page).locator("[data-leika-panel-drag-space]")
    expect(fold).to_have_attribute("aria-label", "Collapse controls")
    fold.press("Enter")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(fold).to_have_attribute("aria-label", "Expand controls")
    fold.press(" ")
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")

    drag(page, center(handle(page)), CANVAS, (320.0, 400.0))
    assert box(panel(page))["x"] != pytest.approx(home["x"], abs=1.0)
    page.wait_for_timeout(450)
    panel(page).locator("[data-leika-panel-drag-space]").dblclick()
    restored = box(panel(page))
    assert (restored["x"], restored["y"]) == pytest.approx((home["x"], home["y"]), abs=0.5)
    expect(body).to_be_visible()


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_docked_panel_collapses_into_its_edge_and_a_button_there_brings_it_back(
    side, leika_server, page
):
    """Docked, a header click collapses the panel out of the window and the
    canvas takes its width. A button centred on that edge shows while the
    pointer is near it and brings the panel back at its width. From the
    keyboard, focus passes between the header and that button."""
    open_app(page, leika_server, side)
    edge = LEFT_EDGE if side == "left" else RIGHT_EDGE
    width = box(panel(page))["width"]
    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(panel(page)).to_be_hidden()
    workspace = box(page.locator("[data-viewport-workspace]"))
    assert (workspace["x"], workspace["width"]) == pytest.approx((0.0, VIEWPORT_W), abs=0.5)

    # Shown as the panel goes, then only while the pointer is near the edge.
    button = reveal_button(page)
    expect(button).to_have_css("opacity", "1")
    page.mouse.move(*CANVAS)
    expect(button).to_have_css("opacity", "0")
    page.mouse.move(*edge)
    expect(button).to_have_css("opacity", "1")
    shown = box(button)
    assert shown["y"] + shown["height"] / 2 == pytest.approx(VIEWPORT_H / 2, abs=1.0)
    inset = shown["x"] if side == "left" else VIEWPORT_W - shown["x"] - shown["width"]
    assert inset == pytest.approx(8.0, abs=0.5)
    button.click()
    expect(panel(page)).to_be_visible()
    expect(button).to_have_count(0)
    assert box(panel(page))["width"] == pytest.approx(width, abs=0.5)

    page.mouse.move(*CANVAS)
    fold = panel(page).locator("[data-leika-panel-drag-space]")
    fold.press("Enter")
    expect(button).to_be_focused()
    page.wait_for_timeout(1_100)
    expect(button).to_have_css("opacity", "1")
    page.keyboard.press("Enter")
    expect(fold).to_be_focused()
    expect(panel(page)).to_be_visible()


def test_every_header_control_shows_a_focus_ring_from_the_keyboard(leika_server, page):
    """Header controls are borderless, so one ring marks keyboard focus on
    each of them, the header's own surface and a docked panel's edge button
    included."""
    leika_server.pages.add("Analysis", page_id="analysis")
    leika_server.gui.add_command("Save run", lambda: None)
    open_app(page, leika_server, "left")
    header = panel(page).locator("[data-leika-panel-header]")
    stops = [
        MARK,
        "[data-leika-page-menu]",
        "[data-leika-panel-drag-space]",
        "[data-leika-command-palette-trigger]",
        "[data-leika-settings-trigger]",
    ]
    page.locator("body").focus()
    for stop in stops:
        page.keyboard.press("Tab")
        control = header.locator(stop)
        expect(control).to_be_focused()
        expect(control).not_to_have_css("box-shadow", "none")

    for _ in range(2):
        page.keyboard.press("Shift+Tab")
    expect(header.locator("[data-leika-panel-drag-space]")).to_be_focused()
    page.keyboard.press("Enter")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(reveal_button(page)).to_be_focused()
    expect(reveal_button(page)).not_to_have_css("box-shadow", "none")


def test_every_surface_that_holds_gui_names_its_paint(leika_server, page):
    """The docked and floating panel, the phone's sheet, popovers and
    dialogs each set `--leika-panel-surface` to their own background, and
    the outline controls on them paint it rather than the window chrome."""
    gui = leika_server.gui
    gui.configure_theme(theme="light")
    gui.add_button("Panel button")
    gui.add_color("Tint", (200, 40, 40))
    with gui.add_folder("Popup", popup=True):
        gui.add_button("Popup button")
    open_leika(page, leika_server.url)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")

    def assert_painted(control: Locator, host: str) -> None:
        """The control's fill and the surface it names are its host's paint."""

        def paint() -> dict[str, str] | None:
            return control.evaluate(
                """(control, host) => {
                    host = control.closest(host);
                    if (host === null) return null;
                    const probe = document.createElement("div");
                    probe.style.backgroundColor = "var(--leika-panel-surface)";
                    control.parentElement.append(probe);
                    const named = getComputedStyle(probe).backgroundColor;
                    probe.remove();
                    return {
                        named,
                        fill: getComputedStyle(control).backgroundColor,
                        surface: getComputedStyle(host).backgroundColor,
                    };
                }""",
                host,
            )

        def painted() -> bool:
            colors = paint()
            return colors is not None and colors["named"] == colors["fill"] == colors["surface"]

        wait_until(painted)

    panel_button = page.get_by_role("button", name="Panel button", exact=True)
    tint = page.locator("[data-leika-color-trigger]")
    for control in (panel_button, tint):
        assert_painted(control, '[data-testid="control-panel"]')
    drag(page, center(handle(page)), CANVAS)
    expect(panel(page)).to_have_attribute("data-leika-placement", "floating")
    for control in (panel_button, tint):
        assert_painted(control, '[data-testid="control-panel"]')

    page.locator("[data-leika-popup-trigger]").click()
    assert_painted(
        page.get_by_role("button", name="Popup button", exact=True),
        '[data-slot="popover-content"]',
    )
    page.keyboard.press("Escape")

    with gui.add_modal("Details"):
        gui.add_button("Modal button")
    assert_painted(
        page.get_by_role("button", name="Modal button", exact=True),
        '[data-slot="dialog-content"]',
    )
    page.keyboard.press("Escape")
    expect(page.locator('[data-slot="dialog-content"]')).to_have_count(0)

    page.set_viewport_size({"width": 420, "height": 700})
    assert_painted(panel_button, "[data-leika-bottom-panel]")


# Where a collapsed floating panel's header sits.
FOLDED_AT = (VIEWPORT_W - 15.0 - CONTROL_WIDTH_PX, 15.0)


# Each header popup's trigger and popup: settings, connection and page menu.
HEADER_POPUPS = (
    ("[data-leika-settings-trigger]", "[data-leika-settings-popover]"),
    (MARK, "[data-leika-connection-popover]"),
    ("[data-leika-page-menu]", '[data-slot="select-content"]'),
)


def test_a_collapsed_floating_panel_autohides_until_its_mark_or_a_header_popup_needs_it(
    leika_server, page
):
    leika_server.pages.add("Analysis", page_id="analysis")
    open_app(page, leika_server)
    click_handle(page)
    card = panel(page)
    mark = card.locator(MARK)
    gear = card.locator("[data-leika-settings-trigger]").locator("..")
    original = box(card)
    assert (original["x"], original["y"]) == pytest.approx(FOLDED_AT, abs=0.5)
    assert original["height"] < 80.0
    workspace = box(page.locator("[data-viewport-workspace]"))
    assert (workspace["x"], workspace["width"]) == pytest.approx((0.0, VIEWPORT_W), abs=0.5)

    # Collapsing under the pointer leaves the header available for a second click.
    expect(card).not_to_have_css("background-color", CLEAR)
    page.mouse.move(*CANVAS)
    page.wait_for_timeout(250)
    expect(card).not_to_have_css("background-color", CLEAR)
    expect(card).to_have_css("background-color", CLEAR)
    expect(card).to_have_css("box-shadow", "none")
    expect(gear).to_have_css("opacity", "0")
    expect(mark).to_have_css("opacity", "0.6")
    assert box(card) == pytest.approx(original, abs=0.5)

    # Only the mark intercepts the pointer; the invisible header is click-through.
    assert page.evaluate(
        """([x, y]) => document.elementFromPoint(x, y)
            .closest('[data-testid="control-panel"]') === null""",
        list(center(gear)),
    )
    mark.hover()
    expect(card).not_to_have_css("background-color", CLEAR)
    expect(gear).to_have_css("opacity", "1")
    expect(mark).to_have_css("opacity", "1")

    # Returning during the grace period cancels the pending hide.
    page.mouse.move(*CANVAS)
    page.wait_for_timeout(250)
    mark.hover()
    page.wait_for_timeout(1_100)
    expect(card).not_to_have_css("background-color", CLEAR)
    page.mouse.move(*CANVAS)
    expect(card).to_have_css("background-color", CLEAR)
    mark.hover()
    click_handle(page)
    expect(card).not_to_have_attribute("data-leika-collapsed", "true")
    page.mouse.move(*CANVAS)
    page.wait_for_timeout(1_100)
    expect(card).not_to_have_css("background-color", CLEAR)

    # Every header popup opens from the collapsed panel and keeps it visible.
    click_handle(page)
    for trigger_selector, content_selector in HEADER_POPUPS:
        trigger = card.locator(trigger_selector)
        content = page.locator(content_selector)
        for dismissal in ("pointer", "keyboard", "trigger"):
            mark.hover()
            trigger.click()
            expect(content).to_be_visible()
            # The press was the button's, not the header's.
            expect(card).to_have_attribute("data-leika-collapsed", "true")
            content.hover()
            page.wait_for_timeout(1_100)
            expect(card).not_to_have_css("background-color", CLEAR)
            page.mouse.move(*CANVAS)
            if dismissal == "pointer":
                page.mouse.click(*CANVAS)
                expect(content).to_be_hidden()
                expect(card).to_have_css("background-color", CLEAR)
            elif dismissal == "keyboard":
                page.keyboard.press("Escape")
                expect(content).to_be_hidden()
                expect(trigger).to_be_focused()
                expect(card).not_to_have_css("background-color", CLEAR)
            else:
                trigger.click()
                expect(content).to_be_hidden()
            expect(card).to_have_attribute("data-leika-collapsed", "true")


def test_a_collapsed_floating_panel_keeps_its_page_menu_in_its_header(leika_server, page):
    """Collapsed, a floating panel keeps its header, page pill included. Idle,
    the pill fades and lets the pointer through with the rest of the header;
    shown, it switches pages without expanding the panel."""
    leika_server.pages.add("Analysis", page_id="analysis")
    open_app(page, leika_server)
    selector = panel(page).locator("[data-leika-page-menu]")

    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    assert box(panel(page))["height"] == pytest.approx(box(handle(page))["height"], abs=0.5)

    page.mouse.move(*CANVAS)
    expect(panel(page)).to_have_css("background-color", CLEAR)
    # The header fades its direct children; the pill sits in one.
    expect(selector.locator("xpath=..")).to_have_css("opacity", "0")
    assert page.evaluate(
        "point => document.elementFromPoint(...point).closest('[data-leika-page-menu]') === null",
        list(center(selector)),
    )

    panel(page).locator(MARK).hover()
    expect(selector.locator("xpath=..")).to_have_css("opacity", "1")
    selector.click()
    page.get_by_role("option", name="Analysis", exact=True).click()
    expect(selector).to_have_attribute("aria-label", "Page: Analysis")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")

    click_handle(page)
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")


# An init script: what the first frame that has the panel shows.
FIRST_PAINT = """new MutationObserver((_, observer) => {
    const panel = document.querySelector('[data-testid="control-panel"]');
    if (panel === null) return;
    observer.disconnect();
    window.firstPaint = {
        placement: panel.dataset.leikaPlacement,
        collapsed: panel.dataset.leikaCollapsed === "true",
        dark: document.documentElement.classList.contains("dark"),
    };
}).observe(document, { childList: true, subtree: true });"""


def test_the_first_frame_has_the_configured_placement_saved_arrangement_and_theme(
    leika_server, page
):
    """The served page names the workspace and carries its theme, so none of
    them waits for the connection's replay, which a slow link takes seconds
    to deliver: a page whose socket never opens shows them from its first
    frame."""
    leika_server.gui.configure_theme(control_layout="right", theme="dark")
    offline = page.context.new_page()
    try:
        offline.add_init_script(NO_SOCKET)
        offline.add_init_script(FIRST_PAINT)

        def first_paint(url: str) -> dict:
            offline.goto(url)
            return offline.wait_for_function("() => window.firstPaint").json_value()

        # A first visit takes the configured placement and theme.
        offline.emulate_media(color_scheme="light")
        assert first_paint(leika_server.url) == {
            "placement": "right",
            "collapsed": False,
            "dark": True,
        }
        open_leika(page, leika_server.url)
        click_handle(page)
        expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
        # A return visit takes the viewer's own arrangement.
        assert first_paint(leika_server.url)["collapsed"] is True
        # The served messages describe the server that served the page.
        assert first_paint(leika_server.url + "/?websocket=ws://127.0.0.1:9") == {
            "placement": "left",
            "collapsed": False,
            "dark": True,
        }
    finally:
        offline.close()


def test_the_arrangement_survives_a_reload_and_one_collapsed_state_spans_layouts(
    leika_server, page
):
    """The phone's sheet folds with the desktop panel, and neither moving the
    panel nor switching to the phone layout remounts the workspace."""
    open_app(page, leika_server)
    page.locator("[data-viewport-workspace]").evaluate("el => { window.__workspace = el; }")
    drag(page, center(handle(page)), CANVAS, LEFT_EDGE)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (grip[0] + 60.0, grip[1]))
    width = box(panel(page))["width"]
    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")

    page.set_viewport_size({"width": 420, "height": 700})
    sheet = page.locator("[data-leika-bottom-panel-handle]")
    expect(sheet).to_have_attribute("aria-expanded", "false")
    sheet.click()
    expect(sheet).to_have_attribute("aria-expanded", "true")
    page.set_viewport_size({"width": int(VIEWPORT_W), "height": int(VIEWPORT_H)})
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    assert page.evaluate(
        "() => window.__workspace === document.querySelector('[data-viewport-workspace]')"
    )

    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    page.reload()
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expand_docked(page, LEFT_EDGE)
    assert box(panel(page))["width"] == pytest.approx(width, abs=1.0)
