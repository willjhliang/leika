"""The desktop control panel: it docks left by default, floats, docks to
either edge, and resizes. Docked, it collapses into its edge; floating, to its
header. The viewer's arrangement is remembered;
`configure_theme(control_layout=...)` only sets where it starts."""

from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import (
    MARK,
    NO_SOCKET,
    Point,
    box,
    center,
    drag,
    expand_docked_panel,
    find_gui_row,
    open_leika,
    peek_docked_panel,
    shortcut,
    wait_until,
)

# Conftest's viewport, and the panel's own width (ControlPanel/controlWidth.ts).
VIEWPORT_W = 960.0
VIEWPORT_H = 700.0
CONTROL_WIDTH_PX = 320.0
MIN_CONTROL_WIDTH_PX = 220.0
# A docked or peeking card's margin (DOCKED_INSET_PX in controlPanelLayout.ts).
DOCKED_INSET = 8.0
# The width's step: one of the pane grid's 60 columns (GRID_DIVISIONS in
# viewport/layout.ts) of the canvas, the window here.
TICK = VIEWPORT_W / 60


def on_tick(width: float) -> float:
    """The width a resize toward `width` lands on."""
    return round(width / TICK) * TICK


# Clear of both edge zones.
CANVAS: Point = (480.0, 360.0)
LEFT_EDGE: Point = (16.0, 300.0)
RIGHT_EDGE: Point = (VIEWPORT_W - 16.0, 300.0)
CLEAR = "rgba(0, 0, 0, 0)"


def open_app(page: Page, server, layout: str | None = "floating") -> None:
    """A workspace with a slider and a folder of text, its panel starting at
    `layout`, or wherever the default puts it for None."""
    if layout is None:
        server.gui.configure_theme(theme="dark")
    else:
        server.gui.configure_theme(control_layout=layout, theme="dark")  # type: ignore[arg-type]
    server.gui.add_slider("Value", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    with server.gui.add_folder("Notes"):
        server.gui.add_text(None, "Alpha body", editable=False, markdown=True)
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
                // The panes' raised edge, resolved through the same utility.
                raised: (() => {
                    const probe = document.createElement("div");
                    probe.className = "shadow-(--leika-shadow-raised)";
                    panel.parentElement.append(probe);
                    const shadow = getComputedStyle(probe).boxShadow;
                    probe.remove();
                    return shadow;
                })(),
            };
        }"""
    )


def assert_docked_paint(page: Page) -> None:
    """Docked, the panel is the card it is floating or peeking, off the window
    chrome with its rounded corners, raised as the panes beside it are."""
    paint = surface(page)
    assert paint["background"] != paint["chrome"], paint
    assert paint["shadow"] == paint["raised"], paint
    assert paint["radius"] != "0px", paint
    # What the panel's contents hide things behind is that card.
    assert paint["panelSurface"] == paint["card"], paint


def reveal_button(page: Page) -> Locator:
    return page.locator("[data-leika-panel-reveal]")


def click_handle(page: Page) -> None:
    """One click on the header, once a collapsed floating panel's header has
    come back under the pointer."""
    if panel(page).get_attribute("data-leika-collapsed") == "true":
        panel(page).locator(MARK).hover()
        page.wait_for_timeout(450)
    panel(page).locator("[data-leika-panel-drag-space]").click()


def hold_header(page: Page) -> Point:
    """Press the header's empty surface and hold it still past the half second
    that resets the panel, leaving the button down; return where it pressed."""
    point = center(panel(page).locator("[data-leika-panel-drag-space]"))
    page.mouse.move(*point)
    page.mouse.down()
    page.wait_for_timeout(700)
    return point


@pytest.mark.parametrize("side", [None, "left", "right"])
def test_the_panel_docks_left_by_default_or_where_the_theme_puts_it(side, leika_server, page):
    """A Rex sidebar: a full-height card 8px in from the window's edges, the
    panes' gap, with the canvas beside it. Toasts, anchored bottom-left, clear
    a panel docked there."""
    open_app(page, leika_server, side)
    docked = box(panel(page))
    assert docked["x"] == pytest.approx(
        VIEWPORT_W - DOCKED_INSET - CONTROL_WIDTH_PX if side == "right" else DOCKED_INSET
    )
    assert docked["y"] == DOCKED_INSET
    assert docked["width"] == pytest.approx(CONTROL_WIDTH_PX, abs=0.5)
    assert docked["height"] == pytest.approx(VIEWPORT_H - 2 * DOCKED_INSET, abs=0.5)
    # The canvas starts past the card and its margin; its own gap then sets
    # the panes off from the card.
    taken = CONTROL_WIDTH_PX + DOCKED_INSET
    canvas = box(page.locator("[data-viewport-workspace]"))
    assert canvas["x"] == pytest.approx(0.0 if side == "right" else taken, abs=0.5)
    assert canvas["width"] == pytest.approx(VIEWPORT_W - taken, abs=0.5)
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
    assert floating["x"] + floating["width"] == pytest.approx(VIEWPORT_W - 16.0, abs=0.5)
    assert floating["y"] == pytest.approx(16.0, abs=0.5)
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
    slot = box(preview)
    page.mouse.up()
    expect(preview).to_have_count(0)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    docked = box(panel(page))
    assert docked == pytest.approx(slot, abs=0.5)
    assert (docked["x"], docked["y"]) == (DOCKED_INSET, DOCKED_INSET)
    assert docked["height"] == pytest.approx(VIEWPORT_H - 2 * DOCKED_INSET, abs=0.5)
    assert canvas_x(page) == pytest.approx(CONTROL_WIDTH_PX + DOCKED_INSET, abs=0.5)
    assert_docked_paint(page)
    # Escape abandons a drag.
    drag(page, center(handle(page)), CANVAS, RIGHT_EDGE, cancel=True)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    assert canvas_x(page) == pytest.approx(CONTROL_WIDTH_PX + DOCKED_INSET, abs=0.5)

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
    assert canvas["width"] == pytest.approx(VIEWPORT_W - CONTROL_WIDTH_PX - DOCKED_INSET, abs=0.5)
    # Once the viewer has placed it, the viewer's arrangement wins.
    leika_server.gui.configure_theme(control_layout="left", theme="dark")
    page.wait_for_timeout(400)
    expect(panel(page)).to_have_attribute("data-leika-placement", "right")


def test_the_side_edges_resize_the_width(leika_server, page):
    """A side edge resizes the width by the ticks a pane divider moves by,
    one of the pane grid's columns of the canvas."""
    open_app(page, leika_server)
    before = box(panel(page))
    assert before["width"] == on_tick(before["width"])
    grip = center(page.get_by_test_id("control-panel-resize-left"))
    drag(page, grip, (grip[0] - 60.0, grip[1]))
    after = box(panel(page))
    assert after["width"] == pytest.approx(before["width"] + 4 * TICK, abs=0.5)
    # The right edge holds still.
    assert after["x"] + after["width"] == pytest.approx(before["x"] + before["width"], abs=1.0)

    # Docked left, the inner edge resizes, the canvas follows, and the minimum holds.
    drag(page, center(handle(page)), CANVAS, LEFT_EDGE)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    expect(page.get_by_test_id("control-panel-resize-left")).to_have_count(0)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (grip[0] + 3 * TICK, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(after["width"] + 3 * TICK, abs=0.5)
    assert canvas_x(page) == pytest.approx(box(panel(page))["width"] + DOCKED_INSET, abs=0.5)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (150.0, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(MIN_CONTROL_WIDTH_PX, abs=1.0)

    # Dragged well past its narrowest, a docked panel collapses into its edge,
    # unless the same drag comes back out or is cancelled; it returns at the
    # width it had.
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    # The inner edge follows the pointer, past the card's inset, by ticks.
    drag(page, grip, (60.0, grip[1]), (300.0, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(on_tick(300.0 - DOCKED_INSET), abs=0.5)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (60.0, grip[1]), cancel=True)
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    drag(page, grip, (60.0, grip[1]))
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(panel(page)).to_be_hidden()
    assert canvas_x(page) == pytest.approx(0.0, abs=0.5)
    expand_docked_panel(page)
    assert box(panel(page))["width"] == pytest.approx(on_tick(300.0 - DOCKED_INSET), abs=0.5)


def test_the_side_edges_resize_from_the_keyboard(leika_server, page):
    """Focused, an edge is a separator that the arrow keys move a tick, Shift
    by four, within a drag's limits. Docked, a step narrower than the narrowest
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
    wait_until(lambda: width() == before["width"] + TICK)
    page.keyboard.press("Shift+ArrowLeft")
    wait_until(lambda: width() == before["width"] + 5 * TICK)
    expect(left).to_have_attribute("aria-valuenow", str(int(before["width"] + 5 * TICK)))
    expect(left.locator("span")).to_have_css("opacity", "1")
    # The other edge holds still.
    after = box(panel(page))
    assert after["x"] + after["width"] == pytest.approx(before["x"] + before["width"], abs=0.5)
    right.focus()
    page.keyboard.press("Shift+ArrowLeft")
    wait_until(lambda: width() == before["width"] + TICK)
    assert box(panel(page))["x"] == pytest.approx(after["x"], abs=0.5)

    drag(page, center(handle(page)), CANVAS, LEFT_EDGE)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")
    right.focus()
    page.keyboard.press("Shift+ArrowRight")
    wait_until(lambda: width() == before["width"] + 5 * TICK)
    assert canvas_x(page) == pytest.approx(width() + DOCKED_INSET, abs=0.5)
    while width() > MIN_CONTROL_WIDTH_PX:
        page.keyboard.press("ArrowLeft")
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    page.keyboard.press("ArrowLeft")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(reveal_button(page)).to_be_focused()
    page.keyboard.press("Enter")
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    assert width() == pytest.approx(MIN_CONTROL_WIDTH_PX, abs=0.5)


def test_a_header_click_collapses_and_a_held_press_sends_it_home(leika_server, page):
    """A header click collapses the panel and another opens it. A press held
    still on the header for half a second returns a moved and resized panel
    to where and how wide it first was while still pressed, and its release
    leaves it open."""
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
    grip = center(page.get_by_test_id("control-panel-resize-left"))
    drag(page, grip, (grip[0] - 4 * TICK, grip[1]))
    moved = box(panel(page))
    assert moved["x"] != pytest.approx(home["x"], abs=1.0)
    assert moved["width"] == pytest.approx(home["width"] + 4 * TICK, abs=0.5)
    hold_header(page)
    assert box(panel(page)) == pytest.approx(home, abs=0.5)
    page.mouse.up()
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    expect(body).to_be_visible()
    assert box(panel(page)) == pytest.approx(home, abs=0.5)


def test_a_held_press_resets_a_docked_panel_and_a_moving_one_drags(leika_server, page):
    """Docked, a held press returns a resized panel to its first width rather
    than collapsing it, and so does one on a collapsed panel's peek. A press
    that moves before the half second drags the panel, however long it is
    then held."""
    open_app(page, leika_server, "left")
    home = box(panel(page))
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (grip[0] + 4 * TICK, grip[1]))
    assert box(panel(page))["width"] == pytest.approx(CONTROL_WIDTH_PX + 4 * TICK, abs=0.5)
    hold_header(page)
    assert box(panel(page)) == pytest.approx(home, abs=0.5)
    page.mouse.up()
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")

    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    peek_docked_panel(page)
    page.wait_for_timeout(300)
    hold_header(page)
    page.mouse.up()
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    assert box(panel(page)) == pytest.approx(home, abs=0.5)

    start = center(panel(page).locator("[data-leika-panel-drag-space]"))
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(start[0] + 160.0, start[1] + 120.0, steps=5)
    page.wait_for_timeout(700)
    page.mouse.up()
    expect(panel(page)).to_have_attribute("data-leika-placement", "floating")
    assert box(panel(page))["x"] == pytest.approx(home["x"] + 160.0, abs=1.0)


def test_a_coarse_pointer_gets_a_wider_resize_edge(leika_server, page):
    """A finger gets a 24px strip on the panel's side edge, centered on it,
    where a mouse gets 8px."""
    open_app(page, leika_server, "left")
    edge = page.get_by_test_id("control-panel-resize-right")
    fine = box(edge)
    assert fine["width"] == pytest.approx(8.0, abs=0.5)
    tablet = page.context.browser.new_context(
        viewport={"width": int(VIEWPORT_W), "height": int(VIEWPORT_H)}, has_touch=True
    )
    try:
        touch = open_leika(tablet.new_page(), leika_server.url)
        assert touch.evaluate("() => matchMedia('(pointer: coarse)').matches")
        coarse = box(touch.get_by_test_id("control-panel-resize-right"))
        assert coarse["width"] == pytest.approx(24.0, abs=0.5)
        assert coarse["x"] + coarse["width"] / 2 == pytest.approx(
            fine["x"] + fine["width"] / 2, abs=0.5
        )
    finally:
        tablet.close()


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_docked_panel_collapses_into_its_edge_and_peeks_from_it(side, leika_server, page):
    """Docked, a header click collapses the panel out of the window and the
    canvas takes its width. The pointer within 256px of that edge slides the
    card's inner 16px into view there, which go again as it leaves; resting
    within 128px slides the card in over the canvas to where it docks, now
    floating, and leaving lets it go. A header click docks it again where it
    is. A mouse sees no button on the edge: from the keyboard, focus passes
    between the header and a button centered on that edge, shown only while
    focused."""
    open_app(page, leika_server, side)
    home = box(panel(page))
    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(panel(page)).to_be_hidden()
    workspace = box(page.locator("[data-viewport-workspace]"))
    assert (workspace["x"], workspace["width"]) == pytest.approx((0.0, VIEWPORT_W), abs=0.5)
    button = reveal_button(page)
    expect(button).to_have_css("opacity", "0")

    def inset(x: float) -> float:
        return x if side == "left" else VIEWPORT_W - x

    # Beyond 256px nothing shows; nearer, a sliver of the card, short of a
    # peek.
    page.mouse.move(inset(264.0), VIEWPORT_H / 2)
    page.wait_for_timeout(300)
    expect(panel(page)).to_be_hidden()
    page.mouse.move(inset(240.0), VIEWPORT_H / 2)
    expect(panel(page)).to_have_attribute("data-leika-sliver", side)
    page.mouse.move(inset(136.0), VIEWPORT_H / 2)
    expect(panel(page)).to_have_attribute("data-leika-sliver", side)
    expect(panel(page)).to_be_visible()
    page.wait_for_timeout(300)
    card = box(panel(page))
    assert inset(card["x"] + card["width"] if side == "left" else card["x"]) == pytest.approx(
        16.0, abs=0.5
    )
    assert (card["y"], card["height"]) == pytest.approx((home["y"], home["height"]), abs=0.5)
    expect(panel(page)).not_to_have_attribute("data-leika-peek", re.compile(""))
    page.mouse.move(*CANVAS)
    expect(panel(page)).not_to_have_attribute("data-leika-sliver", re.compile(""))
    expect(panel(page)).to_be_hidden()

    # Within 128px, the panel peeks over the canvas, which keeps its width.
    page.mouse.move(inset(120.0), VIEWPORT_H / 2)
    expect(panel(page)).to_have_attribute("data-leika-peek", side)
    page.mouse.move(*CANVAS)
    expect(panel(page)).to_be_hidden()
    peek_docked_panel(page)
    expect(panel(page)).to_be_visible()
    page.wait_for_timeout(300)
    assert box(panel(page)) == pytest.approx(home, abs=0.5)
    assert box(page.locator("[data-viewport-workspace]"))["width"] == pytest.approx(
        VIEWPORT_W, abs=0.5
    )
    expect(button).to_have_css("opacity", "0")

    # Leaving lets it go; a header click on a peek docks it where it is.
    page.mouse.move(*CANVAS)
    expect(panel(page)).not_to_have_attribute("data-leika-peek", side)
    expect(panel(page)).to_be_hidden()
    expand_docked_panel(page)
    assert box(panel(page)) == pytest.approx(home, abs=0.5)
    expect(button).to_have_count(0)

    page.mouse.move(*CANVAS)
    fold = panel(page).locator("[data-leika-panel-drag-space]")
    fold.press("Enter")
    expect(button).to_be_focused()
    expect(button).to_have_css("opacity", "1")
    shown = box(button)
    assert shown["y"] + shown["height"] / 2 == pytest.approx(VIEWPORT_H / 2, abs=1.0)
    assert inset(shown["x"] if side == "left" else shown["x"] + shown["width"]) == pytest.approx(
        8.0, abs=0.5
    )
    page.keyboard.press("Enter")
    expect(fold).to_be_focused()
    expect(panel(page)).to_be_visible()


def test_a_collapsed_docked_panel_peeks_from_either_edge_and_docks_where_it_peeked(
    leika_server, page
):
    """Collapsed, a docked panel peeks from whichever edge the pointer rests
    at, covering the corners of the pane beneath, and a header click on the
    peek docks it on that side. Going, it takes
    no pointer, even while it fades. Controls in an edge's band, such as the
    edge pane's title, keep the rest for themselves."""
    leika_server.panes.add_image(np.zeros((8, 8, 3), np.uint8), pane_id="image", title="Image")
    open_app(page, leika_server, "left")
    width = box(panel(page))["width"]
    header = box(panel(page).locator("[data-leika-panel-drag-space]"))
    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    assert page.evaluate(
        """([x, y]) => !document.elementFromPoint(x, y)?.closest('[data-testid="control-panel"]')""",
        [header["x"] + header["width"] / 2, header["y"] + header["height"] / 2],
    )

    title = page.locator('[data-viewport-pane-handle="image"]')
    title.hover(position={"x": 8.0, "y": 8.0})
    assert box(title)["x"] + 8.0 < 128.0
    page.wait_for_timeout(300)
    expect(panel(page)).not_to_have_attribute("data-leika-peek", re.compile(""))

    peek_docked_panel(page, "right")
    page.wait_for_timeout(300)
    card = box(panel(page))
    assert (VIEWPORT_W - card["x"] - card["width"], card["y"]) == pytest.approx(
        (DOCKED_INSET, DOCKED_INSET), abs=0.5
    )
    # It covers the corners of the pane under it: the same inset and radius.
    image = page.locator('[data-viewport-pane="image"]')
    under = box(image)
    assert (under["x"] + under["width"], under["y"]) == pytest.approx(
        (card["x"] + card["width"], card["y"]), abs=0.5
    )
    radius = "element => getComputedStyle(element).borderTopRightRadius"
    assert panel(page).evaluate(radius) == image.evaluate(radius)
    expand_docked_panel(page, "right")
    assert box(panel(page)) == pytest.approx(card, abs=0.5)
    assert box(panel(page))["width"] == pytest.approx(width, abs=0.5)
    assert_docked_paint(page)


class _Scene(BaseHTTPRequestHandler):
    """A stand-in for a Viser server: one blank page."""

    def do_GET(self) -> None:
        body = b"<!doctype html><body data-scene style='margin:0;height:100vh'></body>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


def test_a_collapsed_panel_peeks_over_a_scene_leika_proxies(leika_server, page):
    """A Viser scene Leika proxies is a frame on Leika's own origin, so the
    page hears the pointer over it: the edge bands bring the sliver and the
    peek there as anywhere on the canvas."""
    scene = ThreadingHTTPServer(("127.0.0.1", 0), _Scene)
    threading.Thread(target=scene.serve_forever, daemon=True).start()
    try:
        address = SimpleNamespace(get_port=lambda: scene.server_port, get_host=lambda: "127.0.0.1")
        leika_server.panes.add_viser(address, pane_id="scene", title="Scene")
        open_app(page, leika_server, "left")
        expect(page.frame_locator("iframe").locator("[data-scene]")).to_be_attached()
        click_handle(page)
        expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
        frame = box(page.locator("iframe"))
        y = frame["y"] + frame["height"] / 2
        assert (
            page.evaluate("([x, y]) => document.elementFromPoint(x, y).tagName", [100.0, y])
            == "IFRAME"
        )
        page.mouse.move(*CANVAS)
        page.mouse.move(200.0, y, steps=4)
        expect(panel(page)).to_have_attribute("data-leika-sliver", "left")
        page.mouse.move(100.0, y, steps=4)
        expect(panel(page)).to_have_attribute("data-leika-peek", "left")
    finally:
        scene.shutdown()
        scene.server_close()


@pytest.mark.parametrize("close", ["Escape", "Close"])
def test_a_peek_pauses_under_a_dialog_it_opened_then_follows_the_pointer(close, leika_server, page):
    """A preview opened from a peeking panel takes the pointer off the card;
    the peek is frozen while it is open, then the pointer alone decides,
    however the preview closed: focus handed back to its button holds
    nothing. A field being typed in, or focus the keyboard moved, holds the
    peek until focus leaves the card."""
    leika_server.gui.add_preview_button("Show notes", b"# Notes\n", filename="notes.md")
    leika_server.gui.add_text("Name", "")
    open_app(page, leika_server, "left")
    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    peek_docked_panel(page)
    opener = page.get_by_role("button", name="Show notes", exact=True)
    opener.click()
    dialog = page.locator('[data-slot="dialog-content"]')
    expect(dialog).to_be_visible()
    page.mouse.move(*CANVAS)
    page.wait_for_timeout(1000)
    expect(panel(page)).to_have_attribute("data-leika-peek", "left")
    if close == "Escape":
        page.keyboard.press("Escape")
        expect(opener).to_be_focused()
    else:
        dialog.get_by_role("button", name="Close").click()
    expect(dialog).to_have_count(0)
    expect(panel(page)).not_to_have_attribute("data-leika-peek", "left")
    expect(panel(page)).to_be_hidden()

    peek_docked_panel(page)
    page.get_by_role("textbox", name="Name").click()
    page.mouse.move(*CANVAS)
    page.wait_for_timeout(1000)
    expect(panel(page)).to_have_attribute("data-leika-peek", "left")
    page.keyboard.press("Shift+Tab")
    expect(opener).to_be_focused()
    page.wait_for_timeout(1000)
    expect(panel(page)).to_have_attribute("data-leika-peek", "left")
    page.mouse.click(*CANVAS)
    expect(panel(page)).not_to_have_attribute("data-leika-peek", "left")


def test_a_peek_holds_while_a_popup_or_a_press_from_it_lasts(leika_server, page):
    """Every popup a peeking panel opens, from a control or its header, says
    so on its trigger (`aria-expanded`), as a screen reader needs. The peek
    holds while one is open, the pointer over it or anywhere else, and while
    the pointer rests on a hint the card opened; once it closes, the pointer
    decides. A press that began on the card, such as selecting its text past
    its edge, holds the peek until released."""
    leika_server.pages.add("Analysis", page_id="analysis")
    gui = leika_server.gui
    with gui.add_form(label="Annotation"):
        gui.add_text("Title", "Interesting spike")
    with gui.add_folder("Extras", popup=True):
        gui.add_button("Inside")
    gui.add_color("Tint", (200, 40, 40))
    gui.add_dropdown("Choice", ("one", "two", "three"), hint="Which one to show")
    gui.add_dropdown("Many", tuple(f"option {i}" for i in range(150)))
    open_app(page, leika_server, "left")
    click_handle(page)
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    card = panel(page)
    form = card.locator("[data-leika-form-trigger]")
    for trigger in (
        form,
        card.locator("[data-leika-popup-trigger]"),
        card.locator("[data-leika-color-trigger]"),
        # A modal popup hides the panel from the accessibility tree.
        card.get_by_role("combobox", name="Choice", include_hidden=True),
        card.get_by_role("combobox", name="Many", include_hidden=True),
        *(card.locator(selector) for selector, _ in HEADER_POPUPS),
    ):
        peek_docked_panel(page)
        trigger.click()
        expect(trigger).to_have_attribute("aria-expanded", "true")
        page.keyboard.press("Escape")
        expect(trigger).not_to_have_attribute("aria-expanded", "true")

    peek_docked_panel(page)
    form.click()
    page.locator("[data-leika-form-popover]").hover()
    page.mouse.move(*CANVAS)
    page.wait_for_timeout(450)
    expect(card).to_have_attribute("data-leika-peek", "left")
    page.keyboard.press("Escape")
    expect(card).not_to_have_attribute("data-leika-peek", re.compile(""))

    peek_docked_panel(page)
    card.get_by_text("Choice", exact=True).hover()
    hint = page.locator('[data-slot="tooltip-content"]')
    expect(hint).to_be_visible()
    page.mouse.move(*center(hint), steps=3)
    page.wait_for_timeout(450)
    expect(card).to_have_attribute("data-leika-peek", "left")
    expect(hint).to_be_visible()
    page.mouse.move(*CANVAS)
    expect(card).not_to_have_attribute("data-leika-peek", re.compile(""))

    peek_docked_panel(page)
    words = box(page.get_by_text("Alpha body", exact=True))
    page.mouse.move(words["x"] + 2.0, words["y"] + words["height"] / 2)
    page.mouse.down()
    page.mouse.move(*CANVAS, steps=4)
    page.wait_for_timeout(450)
    expect(card).to_have_attribute("data-leika-peek", "left")
    page.mouse.up()
    expect(card).not_to_have_attribute("data-leika-peek", re.compile(""))


def test_every_header_control_shows_a_focus_ring_from_the_keyboard(leika_server, page):
    """Header controls are borderless, so the controls' one ring marks
    keyboard focus on each of them, the header's own surface and a docked
    panel's edge button included."""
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
        expect(control).to_have_css("outline-style", "solid")

    for _ in range(2):
        page.keyboard.press("Shift+Tab")
    expect(header.locator("[data-leika-panel-drag-space]")).to_be_focused()
    page.keyboard.press("Enter")
    expect(panel(page)).to_have_attribute("data-leika-collapsed", "true")
    expect(reveal_button(page)).to_be_focused()
    expect(reveal_button(page)).to_have_css("outline-style", "solid")


def test_the_panel_and_the_workspace_are_landmarks_with_the_panel_first(leika_server, page):
    """The panel is the page's complementary landmark and the workspace its
    main one. The panel comes first, so Tab reaches its header before any
    pane, wherever it is docked."""
    leika_server.panes.add_image(np.zeros((8, 8, 3), np.uint8), pane_id="image", title="Image")
    open_app(page, leika_server, "right")
    expect(panel(page)).to_have_role("complementary")
    expect(panel(page)).to_have_accessible_name("Controls")
    workspace = page.get_by_role("main", name="Workspace")
    expect(workspace.locator("[data-viewport-workspace]")).to_have_count(1)
    page.locator("body").focus()
    page.keyboard.press("Tab")
    expect(panel(page).locator(MARK)).to_be_focused()


def test_numbers_in_the_panel_keep_their_width_as_they_change(leika_server, page):
    """The panel sets figures tabular, so a live number does not move the
    text around it as its digits change; so do the popouts and modals that
    show controls outside it."""
    gui = leika_server.gui
    for digits in ("1111111111", "0000000000"):
        gui.add_text(None, f"Frame **{digits}**", editable=False, markdown=True)
    with gui.add_folder("Options", popup=True):
        gui.add_number("Popup gain", 1.0)
    with gui.add_form(label="Settings"):
        gui.add_number("Form gain", 1.0)
    open_app(page, leika_server)
    widths = [
        box(panel(page).locator("strong", has_text=digits))["width"]
        for digits in ("1111111111", "0000000000")
    ]
    assert widths[0] == pytest.approx(widths[1], abs=0.5), widths

    def figures(name: str) -> str:
        field = page.get_by_role("spinbutton", name=name)
        return field.evaluate("el => getComputedStyle(el).fontVariantNumeric")

    for kind, name in (("popup", "Popup gain"), ("form", "Form gain")):
        panel(page).locator(f"[data-leika-{kind}-trigger]").click()
        assert figures(name) == "tabular-nums", kind
        page.keyboard.press("Escape")
    with gui.add_modal("Details"):
        gui.add_number("Modal gain", 1.0)
    assert figures("Modal gain") == "tabular-nums"


def test_the_panel_first_paints_in_its_own_typeface(leika_server, page):
    """While a page loads, each frame of its replay renders as it arrives, so
    the panel shows before the panes. Its typeface has loaded by then, so its
    text never paints in the fallback font and reflows a frame later."""
    leika_server.gui.add_checkbox("Enabled", True)
    leika_server.panes.add_image(np.zeros((32, 32, 3), np.uint8), title="Camera")
    page.add_init_script(
        """addEventListener("DOMContentLoaded", () => {
          const tick = () => {
            const panel = document.querySelector("[data-leika-panel-body]");
            if (!panel?.innerText.includes("Enabled")) return requestAnimationFrame(tick);
            const { fontSize, fontFamily } = getComputedStyle(panel);
            window.__leikaFirstPanelPaint = {
              faceLoaded: document.fonts.check(`${fontSize} ${fontFamily}`, panel.innerText),
            };
          };
          requestAnimationFrame(tick);
        })"""
    )
    open_leika(page, leika_server.url)
    first_paint = page.wait_for_function("() => window.__leikaFirstPanelPaint").json_value()
    assert first_paint == {"faceLoaded": True}


def test_the_shells_icon_buttons_say_what_they_do_in_its_tooltip(leika_server, page):
    """The header's icon buttons, a pane's zoom and a docked panel's edge
    button show what they do in the shell's tooltip, the zoom with its
    shortcut, rather than in a native title; a press on any of them is the
    button's, not the header's."""
    leika_server.gui.add_command("Save run", lambda: None)
    leika_server.panes.add_image(np.zeros((8, 8, 3), np.uint8), pane_id="image", title="Image")
    open_app(page, leika_server, "left")
    tooltip = page.locator('[data-slot="tooltip-content"][data-open]')
    zoom = page.locator('[data-viewport-pane-zoom="image"]')
    for selector, hint in (
        (MARK, "Connected"),
        ("[data-leika-command-palette-trigger]", f"Command palette ({shortcut(page, 'K')})"),
        ("[data-leika-settings-trigger]", "Settings"),
    ):
        panel(page).locator(selector).hover()
        expect(tooltip).to_have_text(hint)
    zoom.hover()
    expect(tooltip).to_have_text(f"Zoom ({shortcut(page, 'E')})")
    zoom.click()
    expect(zoom).to_have_attribute("aria-pressed", "true")
    page.mouse.move(*CANVAS)
    zoom.hover()
    expect(tooltip).to_have_text(f"Restore layout ({shortcut(page, 'E')})")
    titled = "[data-leika-panel-header] [title], [data-viewport-pane-zoom][title]"
    expect(page.locator(titled)).to_have_count(0)

    panel(page).locator("[data-leika-command-palette-trigger]").click()
    expect(page.locator("[data-leika-command-palette]")).to_be_visible()
    page.keyboard.press("Escape")
    expect(panel(page)).not_to_have_attribute("data-leika-collapsed", "true")
    # Once the palette has closed and handed focus back, the edge's button, a
    # keyboard's way back, names itself when Tab brings focus to it; focus
    # that the collapsing Enter moved there opens no hint.
    expect(page.locator("[data-leika-command-palette]")).to_have_count(0)
    expect(panel(page).locator("[data-leika-command-palette-trigger]")).to_be_focused()
    panel(page).locator("[data-leika-panel-drag-space]").press("Enter")
    expect(reveal_button(page)).to_be_focused()
    expect(tooltip).to_have_count(0)
    # It leads the page's focus order, where a Shift+Tab has no stop in the
    # page to go back to, so focus goes on and comes back.
    page.keyboard.press("Tab")
    page.keyboard.press("Shift+Tab")
    expect(reveal_button(page)).to_be_focused()
    expect(tooltip).to_have_text("Expand controls")
    expect(reveal_button(page)).not_to_have_attribute("title", re.compile(""))


def test_a_header_popout_grows_from_its_trigger(leika_server, page):
    """A header popout aligns to the header's edge on its trigger's side, so
    it scales from its corner there, under the trigger: the mark's from the
    top left, the gear's from the top right."""
    open_app(page, leika_server, "left")
    for trigger_selector, popout_selector in (
        (MARK, "[data-leika-connection-popover]"),
        ("[data-leika-settings-trigger]", "[data-leika-settings-popover]"),
    ):
        trigger = panel(page).locator(trigger_selector)
        trigger.click()
        popout = page.locator(popout_selector)
        expect(popout).to_be_visible()
        x, y = popout.evaluate(
            """async popout => {
                await Promise.all(popout.getAnimations().map((a) => a.finished));
                const [x, y] = getComputedStyle(popout).transformOrigin.split(" ");
                return [popout.getBoundingClientRect().left + parseFloat(x), parseFloat(y)];
            }"""
        )
        under = box(trigger)
        assert under["x"] - 0.5 <= x <= under["x"] + under["width"] + 0.5, (x, under)
        assert y == 0.0
        page.keyboard.press("Escape")
        expect(popout).to_be_hidden()


def test_every_surface_that_holds_gui_names_its_paint(leika_server, page):
    """The docked and floating panel, the phone's sheet, popovers and
    dialogs each set `--leika-panel-surface` to their own background, so what
    must hide what it passes over, as a carried list row, paints it rather
    than the window chrome."""
    gui = leika_server.gui
    gui.configure_theme(theme="light")
    gui.add_button("Panel button")
    gui.add_color("Tint", (200, 40, 40))
    with gui.add_folder("Popup", popup=True):
        gui.add_button("Popup button")
    open_leika(page, leika_server.url)
    expect(panel(page)).to_have_attribute("data-leika-placement", "left")

    def assert_painted(control: Locator, host: str) -> None:
        """The surface named where the control sits is its host's paint."""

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
                        surface: getComputedStyle(host).backgroundColor,
                    };
                }""",
                host,
            )

        def painted() -> bool:
            colors = paint()
            return colors is not None and colors["named"] == colors["surface"]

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


def test_menus_dialogs_and_toasts_float_as_the_floating_panel_does(leika_server, page):
    """One family of floating surfaces: a menu, a dialog and a toast take the
    floating panel's corners and shadow rather than shadcn's stock ones."""
    gui = leika_server.gui
    gui.configure_theme(control_layout="floating", theme="light")
    gui.add_dropdown("Mode", ["Alpha", "Beta"])
    open_leika(page, leika_server.url)
    expect(panel(page)).to_have_attribute("data-leika-placement", "floating")

    def frame(locator: Locator) -> dict[str, str]:
        return locator.evaluate(
            "el => { const s = getComputedStyle(el);"
            " return {radius: s.borderTopLeftRadius, shadow: s.boxShadow}; }"
        )

    floating = frame(panel(page))
    assert floating["radius"] != "0px", floating
    find_gui_row(page, "Mode").get_by_role("combobox").click()
    menu = page.locator('[data-slot="select-content"][data-open]')
    assert frame(menu) == floating
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)

    with gui.add_modal("Details"):
        gui.add_button("Modal button")
    assert frame(page.locator('[data-slot="dialog-content"]')) == floating
    page.keyboard.press("Escape")
    expect(page.locator('[data-slot="dialog-content"]')).to_have_count(0)

    gui.add_notification("Export finished", auto_close_seconds=None)
    toast = page.locator('[data-slot="toast"]')
    expect(toast).to_be_visible()
    assert frame(toast) == floating


# Where a collapsed floating panel's header sits.
FOLDED_AT = (VIEWPORT_W - 16.0 - CONTROL_WIDTH_PX, 16.0)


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
    gear = card.locator("[data-leika-settings-trigger]")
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
                # Whether focus a key returns to a clicked trigger is keyboard
                # focus is the browser's call; the card stays where it is.
                if trigger.evaluate("el => el.matches(':focus-visible')"):
                    expect(card).not_to_have_css("background-color", CLEAR)
                else:
                    expect(card).to_have_css("background-color", CLEAR)
            else:
                trigger.click()
                expect(content).to_be_hidden()
            expect(card).to_have_attribute("data-leika-collapsed", "true")


def test_a_collapsed_floating_panel_returns_quickly_and_fades_slowly(leika_server, page):
    """The collapsed header answers the pointer in 120ms; its idle fade,
    which nobody waits for, takes 300ms. Reduced motion leaves the card
    still, and its buttons their own short fade."""
    open_app(page, leika_server)
    page.emulate_media(reduced_motion="no-preference")
    click_handle(page)
    card = panel(page)
    gear = card.locator("[data-leika-settings-trigger]")

    def durations() -> list[str]:
        return [
            element.evaluate("e => getComputedStyle(e).transitionDuration")
            for element in (card, gear)
        ]

    page.mouse.move(*CANVAS)
    expect(card).to_have_attribute("data-leika-idle", "true")
    assert durations() == ["0.3s, 0.3s", "0.3s"]
    card.locator(MARK).hover()
    expect(card).not_to_have_attribute("data-leika-idle", "true")
    assert durations() == ["0.12s, 0.12s", "0.12s"]
    page.emulate_media(reduced_motion="reduce")
    assert durations()[0] == "0s"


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
    expand_docked_panel(page)
    assert box(panel(page))["width"] == pytest.approx(width, abs=1.0)


def test_a_keyboard_close_of_a_header_popout_pops_no_tooltip(leika_server, page):
    """Escape hands focus back to the popout's button without opening its
    tooltip, which would cover the panel and take the next Escape; tabbing
    away and back shows it."""
    leika_server.gui.add_button("Run")
    open_app(page, leika_server, "left")
    tooltip = page.locator('[data-slot="tooltip-content"]')
    settings = panel(page).locator("[data-leika-settings-trigger]")
    settings.click()
    popout = page.locator("[data-leika-settings-popover]")
    expect(popout).to_be_visible()
    page.mouse.move(*CANVAS)
    page.keyboard.press("Escape")
    expect(popout).to_be_hidden()
    expect(settings).to_be_focused()
    page.wait_for_timeout(300)
    expect(tooltip).to_have_count(0)
    page.keyboard.press("Tab")
    expect(settings).not_to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(tooltip).to_have_text("Settings")
