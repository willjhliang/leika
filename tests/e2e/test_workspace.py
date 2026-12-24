from __future__ import annotations

import re

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import (
    box,
    center,
    drag,
    expand_docked_panel,
    find_gui_row,
    open_leika,
    serve_scene,
    slow_transitions,
    wait_until,
)


def pane(page: Page, pane_id: str, part: str = "") -> Locator:
    return page.locator(f'[data-viewport-pane{part}="{pane_id}"]')


def canvas(page: Page) -> dict[str, float]:
    return box(page.locator("[data-viewport-grid-canvas]"))


def pane_gap(page: Page) -> float:
    """The chrome gap between panes in the workspace's current style."""
    return page.locator("[data-viewport-workspace]").evaluate(
        "e => parseFloat(getComputedStyle(e).getPropertyValue('--leika-pane-gap'))"
    )


def wait_for_layout(page: Page) -> None:
    """Wait out the transitions that ease cards and dividers to their places,
    which run with motion on whenever a pane comes or goes."""
    page.wait_for_function(
        """root => !root.getAnimations({subtree: true})
          .some(animation => animation instanceof CSSTransition)""",
        arg=page.locator("[data-viewport-workspace]").element_handle(),
    )


def test_image_panes_tile_resize_persist_and_update(leika_server, leika_page):
    page = leika_page
    row = leika_server.panes.add_row()
    left = row.add_image(np.zeros((24, 32, 3), dtype=np.uint8), pane_id="left", title="Left")
    row.add_image(np.full((24, 32, 3), 255, dtype=np.uint8), pane_id="right", title="Right")
    expect(pane(page, "right")).to_be_visible()
    assert pane(page, "scene").count() == 0

    left_box, right_box = box(pane(page, "left")), box(pane(page, "right"))
    gap = pane_gap(page)
    assert gap == 8
    assert abs(left_box["y"] - right_box["y"]) < 2
    assert abs(left_box["height"] - right_box["height"]) < 2
    assert abs(right_box["x"] - (left_box["x"] + left_box["width"]) - gap) < 2
    # The same gap separates the cards from the edge of the canvas.
    assert abs(left_box["x"] - canvas(page)["x"] - gap / 2) < 1

    # An update replaces the image's source, not its element.
    image = pane(page, "left").locator("img")
    renderer_images = page.locator(
        '[data-viewport-pane-content="left"] > [data-viewport-pane-renderer] > img'
    )
    expect(image).to_have_attribute("src", re.compile(r"^blob:"))
    expect(renderer_images).to_have_count(1)
    old_source = image.get_attribute("src")
    image.evaluate("element => { element.dataset.identity = 'kept'; }")
    left.title = "Updated left"
    left.fit = "fill"
    left.update(np.full((24, 32, 3), 127, dtype=np.uint8))
    expect(pane(page, "left", "-title")).to_have_text("Updated left")
    expect(image).to_have_css("object-fit", "cover")
    expect(image).not_to_have_attribute("src", old_source or "")
    expect(renderer_images).to_have_count(1)
    expect(image).to_have_attribute("data-identity", "kept")

    # A dragged divider's layout survives a reload.
    x, y = center(page.locator('[data-viewport-divider-direction="row"]').first)
    before = box(pane(page, "left"))["width"]
    drag(page, (x, y), (x + 70, y), steps=8)
    after = box(pane(page, "left"))["width"]
    assert after > before + 20
    page.reload()
    expect(pane(page, "left")).to_be_visible(timeout=10_000)
    assert abs(box(pane(page, "left"))["width"] - after) < 3

    left.visible = False
    expect(pane(page, "left")).to_have_count(0)
    left.visible = True
    expect(pane(page, "left")).to_be_visible()
    left.remove()
    expect(pane(page, "left")).to_have_count(0)


@pytest.mark.parametrize("direction", ["row", "column"])
@pytest.mark.parametrize("viewport", [(960, 700), (1200, 520), (650, 950)])
def test_dividers_snap_to_sixtieths_of_each_workspace_axis(
    leika_server, leika_page, direction, viewport
):
    page = leika_page
    page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
    container = (
        leika_server.panes.add_row() if direction == "row" else leika_server.panes.add_column()
    )
    container.add_pane(pane_id="first", title="First")
    container.add_pane(pane_id="second", title="Second")
    expect(pane(page, "second")).to_be_visible()
    divider = page.locator(f'[data-viewport-divider-direction="{direction}"]')
    expect(divider).to_have_attribute("aria-valuenow", "30")
    expect(divider).to_have_attribute("role", "separator")
    workspace = canvas(page)
    dimension = "width" if direction == "row" else "height"
    gap = pane_gap(page)

    def first_slot() -> float:
        # A card is its grid slot less half a gap on each side.
        return box(pane(page, "first"))[dimension] + gap

    assert abs(box(pane(page, "first"))[dimension] - box(pane(page, "second"))[dimension]) <= 1
    assert abs(first_slot() - workspace[dimension] / 2) <= 1

    # The pointer learns of a comfortable divider from its cursor alone;
    # keyboard focus marks it.
    mark = divider.locator("span")
    divider.hover()
    expect(divider).to_have_css("cursor", "col-resize" if direction == "row" else "row-resize")
    expect(mark).to_have_css("opacity", "0")
    expect(divider).to_have_attribute("aria-valuetext", "First 50%, Second 50%")
    divider.focus()
    divider.press("ArrowRight" if direction == "row" else "ArrowDown")
    expect(divider).to_have_attribute("aria-valuenow", "31")
    expect(divider).to_have_attribute("aria-valuetext", "First 52%, Second 48%")
    announcement = page.locator("[data-viewport-workspace] > [aria-live]")
    expect(announcement).to_have_text("Resized First to 52% and Second to 48%.")
    expect(mark).to_have_css("opacity", "1")
    assert abs(first_slot() - workspace[dimension] * 31 / 60) <= 1
    divider.press("Shift+ArrowLeft" if direction == "row" else "Shift+ArrowUp")
    expect(divider).to_have_attribute("aria-valuenow", "27")
    assert abs(first_slot() - workspace[dimension] * 27 / 60) <= 1

    # Hovering lets the divider's transition settle before the grab point is
    # measured. The grab is off-center, inside the gap, and resizing keeps the
    # pointer's offset from the line.
    divider.hover()
    x, y = center(divider)
    if direction == "row":
        start, target = (x + 2, y), (workspace["x"] + workspace["width"] * 0.75 + 2, y)
    else:
        start, target = (x, y + 2), (x, workspace["y"] + workspace["height"] * 0.75 + 2)
    drag(page, start, target, steps=8)
    expect(divider).to_have_attribute("aria-valuenow", "45")
    expect(announcement).to_have_text("Resized First to 75% and Second to 25%.")
    assert abs(first_slot() - workspace[dimension] * 0.75) <= 1


def test_row_below_a_pane_divides_equally(leika_server, leika_page):
    leika_server.panes.add_pane(pane_id="scene", title="Scene")
    row = leika_server.panes.add_row(relative_to="scene", placement="bottom")
    for index in range(3):
        row.add_pane(pane_id=f"camera-{index}", title=f"Camera {index}")
    expect(pane(leika_page, "camera-2")).to_be_visible()
    scene = box(pane(leika_page, "scene"))
    gap = pane_gap(leika_page)
    for index in range(3):
        camera = box(pane(leika_page, f"camera-{index}"))
        assert abs(camera["y"] - scene["y"] - scene["height"] - gap) < 3
        # Each card is a third of the scene's slot, less the gap.
        assert abs(camera["width"] - (scene["width"] + gap) / 3 + gap) < 3


def test_pane_drop_preview_matches_committed_vertical_split(leika_server, leika_page):
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    expect(pane(page, "second")).to_be_visible()
    target = box(pane(page, "second"))
    page.mouse.move(*center(pane(page, "first", "-handle")))
    page.mouse.down()
    page.mouse.move(
        target["x"] + target["width"] / 2, target["y"] + target["height"] * 0.9, steps=8
    )
    hint = page.locator('[data-viewport-drop-hint="split"]')
    expect(hint).to_be_visible()
    # The chip at the pointer stands in for the title pill, at its height.
    chip = page.locator("[data-viewport-drag-indicator]")
    assert box(chip)["height"] == box(pane(page, "first", "-handle"))["height"] == 28
    preview = box(hint)
    workspace = canvas(page)
    gap = pane_gap(page)
    # The preview is the card the pane would become: the lower half of the
    # canvas, less half a gap all round.
    assert abs(preview["y"] - workspace["y"] - workspace["height"] / 2 - gap / 2) <= 1
    assert abs(preview["height"] - workspace["height"] / 2 + gap) <= 1
    page.mouse.up()
    expect(hint).to_have_count(0)
    actual = box(pane(page, "first"))
    for key in ["x", "y", "width", "height"]:
        assert abs(actual[key] - preview[key]) <= 1
    announcement = page.locator("[data-viewport-workspace] > [aria-live]")
    expect(announcement).to_have_text("Moved First below Second.")

    # Escape ends a drag where it started.
    start, second = center(pane(page, "first", "-handle")), center(pane(page, "second"))
    drag(page, start, second, cancel=True)
    expect(announcement).to_have_text("Drag cancelled.")
    assert box(pane(page, "first")) == actual


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_a_dragged_handle_stays_where_the_pointer_took_it(leika_server, leika_page, motion):
    """A press moves nothing. From the first move, the pointer carries the
    handle, and then the drag preview in its place and size, at the offset it
    had at the press: a title cut short in its pane, an untitled pane's grip,
    and past the window's edges."""
    page = leika_page
    page.emulate_media(reduced_motion=motion)
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="long", title="A title long enough to be cut short in its pane")
    row.add_pane(pane_id="grip")
    row.add_pane(pane_id="last", title="Last")
    expect(pane(page, "last")).to_be_visible()
    wait_for_layout(page)
    preview = page.locator("[data-viewport-drag-indicator]")
    width = page.viewport_size["width"]

    for pane_id, grab in (("long", 0.9), ("grip", 0.5), ("last", 0.7)):
        handle = pane(page, pane_id, "-handle")
        start = box(handle)
        x, y = start["x"] + start["width"] * grab, start["y"] + start["height"] * 0.3
        # The press, up to and past the 4px that make it a drag, across the
        # panes toward the window's middle, then to the window's left and
        # right edges. The pointer stays in the window: a move a test sends
        # past it reaches Firefox at the wrong place.
        across = 200 if x < width / 2 else -200
        moves = [(0, 0), (1, 0), (2, 1), (3, 2), (4, 3), (5, 3), (8, 6), (across, 150)]
        moves += [(2 - x, 300), (width - 2 - x, 200)]
        page.mouse.move(x, y)
        page.mouse.down()
        try:
            for dx, dy in moves:
                if (dx, dy) != (0, 0):
                    page.mouse.move(x + dx, y + dy)
                page.evaluate("() => new Promise(requestAnimationFrame)")
                shown = box(preview if preview.count() else handle)
                expected = {**start, "x": start["x"] + dx, "y": start["y"] + dy}
                assert shown == pytest.approx(expected, abs=1), (pane_id, dx, dy)
            expect(preview).to_be_visible()
        finally:
            page.keyboard.press("Escape")
            page.mouse.up()
        expect(preview).to_have_count(0)
        assert box(handle) == pytest.approx(start, abs=0.5)


TOUCH = """([type, x, y]) => {
  const init = {pointerId: 7, pointerType: "touch", isPrimary: true, clientX: x,
    clientY: y, bubbles: true, cancelable: true};
  const target = type === "pointerdown"
    ? document.querySelector('[data-viewport-pane-handle="first"]') : window;
  target.dispatchEvent(new PointerEvent(type, init));
}"""


def test_the_drag_preview_shows_over_the_panel_and_follows_a_finger(leika_server, leika_page):
    """A dragged pane's title shows over the control panel too. A finger's
    drag starts past 10px, not a mouse's 4px, and the finger carries the
    title from where it took it, as a mouse does."""
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    expect(pane(page, "second")).to_be_visible()
    pill = page.locator("[data-viewport-drag-indicator]")

    panel = center(page.get_by_test_id("control-panel"))
    page.mouse.move(*center(pane(page, "first", "-handle")))
    page.mouse.down()
    try:
        page.mouse.move(*panel, steps=8)
        expect(pill).to_be_visible()
        # Hit-testable for a moment, the pill is what the panel shows there.
        assert pill.evaluate(
            """pill => {
              pill.style.pointerEvents = "auto";
              const {left, top, width, height} = pill.getBoundingClientRect();
              const shown = document.elementFromPoint(left + width / 2, top + height / 2);
              pill.style.pointerEvents = "";
              return pill.contains(shown);
            }"""
        )
    finally:
        page.keyboard.press("Escape")
        page.mouse.up()
    expect(pill).to_have_count(0)

    handle = pane(page, "first", "-handle")
    start = box(handle)
    x, y = center(handle)
    page.evaluate(TOUCH, ["pointerdown", x, y])
    page.evaluate(TOUCH, ["pointermove", x + 8, y + 8])
    page.evaluate("() => new Promise(requestAnimationFrame)")
    expect(pill).to_have_count(0)
    moved = {**start, "x": start["x"] + 8, "y": start["y"] + 8}
    assert box(handle) == pytest.approx(moved, abs=0.5)
    page.evaluate(TOUCH, ["pointermove", x + 40, y + 120])
    expect(pill).to_be_visible()
    moved = {**start, "x": start["x"] + 40, "y": start["y"] + 120}
    assert box(pill) == pytest.approx(moved, abs=0.5)
    page.evaluate(TOUCH, ["pointercancel", x + 40, y + 120])
    expect(pill).to_have_count(0)
    assert box(handle) == pytest.approx(start, abs=0.5)


def test_dividers_are_wider_to_grab_on_a_touch_screen(leika_server, page):
    """A finger gets a 24px strip to grab a divider by, however thin the gap."""
    context = page.context.browser.new_context(
        viewport={"width": 1024, "height": 768}, has_touch=True
    )
    try:
        tablet = open_leika(context.new_page(), leika_server.url)
        row = leika_server.panes.add_row()
        row.add_pane(pane_id="first", title="First")
        row.add_pane(pane_id="second", title="Second")
        divider = tablet.locator("[data-viewport-divider]")
        expect(divider).to_have_count(1)
        assert tablet.evaluate("matchMedia('(pointer: coarse)').matches")
        assert box(divider)["width"] == 24
    finally:
        context.close()


def test_a_page_reload_keeps_the_zoom_but_another_tab_starts_tiled(leika_server, leika_page):
    """A phone discards a backgrounded tab and loads it again: the zoomed pane
    fills the page again once it arrives."""
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    pane(page, "second", "-zoom").click()
    expect(pane(page, "second")).to_have_attribute("data-viewport-pane-zoomed", "true")
    page.reload()
    expect(pane(page, "second")).to_have_attribute("data-viewport-pane-zoomed", "true")
    expect(pane(page, "first")).to_be_hidden()
    other = open_leika(page.context.new_page(), leika_server.url)
    expect(pane(other, "second")).to_be_visible()
    expect(other.locator("[data-viewport-pane-zoomed]")).to_have_count(0)
    other.close()


def test_zoom_fills_the_canvas_and_restores(leika_server, leika_page):
    """Zoom is browser-local: the zoom button, a title double-click and Mod+E
    toggle it, and Escape restores unless a popup takes the key. The title's
    focus ring shows only for the keyboard."""
    page = leika_page
    leika_server.gui.add_dropdown("Choice", options=("alpha", "beta"))
    row = leika_server.panes.add_row()
    first = row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    expect(pane(page, "second")).to_be_visible()
    tiled = box(pane(page, "first"))
    dividers = page.locator("[data-viewport-divider]")
    expect(dividers).to_have_count(1)

    def expect_zoomed(zoomed_id: str, other_id: str) -> None:
        zoomed = pane(page, zoomed_id)
        expect(zoomed).to_have_attribute("data-viewport-pane-zoomed", "true")
        expect(pane(page, other_id)).to_be_hidden()
        expect(pane(page, zoomed_id, "-zoom")).to_have_attribute("aria-pressed", "true")
        expect(dividers).to_have_count(0)
        area, rect, gap = canvas(page), box(zoomed), pane_gap(page)
        for key in ["x", "y"]:
            assert abs(rect[key] - area[key] - gap / 2) <= 1
        for key in ["width", "height"]:
            assert abs(rect[key] - area[key] + gap) <= 1

    def expect_tiled() -> None:
        expect(page.locator("[data-viewport-pane-zoomed]")).to_have_count(0)
        expect(pane(page, "first")).to_be_visible()
        expect(pane(page, "second")).to_be_visible()
        expect(dividers).to_have_count(1)
        restored = box(pane(page, "first"))
        for key in ["x", "y", "width", "height"]:
            assert abs(restored[key] - tiled[key]) <= 1

    pane(page, "first", "-zoom").click()
    expect_zoomed("first", "second")
    # Rearranging is off while zoomed: a title drag previews nothing.
    grab = center(pane(page, "first", "-handle"))
    page.mouse.move(*grab)
    page.mouse.down()
    page.mouse.move(grab[0], grab[1] + 300, steps=8)
    expect(page.locator("[data-viewport-drop-hint]")).to_have_count(0)
    expect(page.locator("[data-viewport-drag-indicator]")).to_have_count(0)
    page.mouse.up()
    page.keyboard.press("Escape")
    expect_tiled()

    pane(page, "second", "-handle").dblclick()
    expect_zoomed("second", "first")
    pane(page, "second", "-handle").dblclick()
    expect_tiled()

    # Mod+E acts on the pane under the pointer, unless the keyboard was used
    # last and a pane's title row has focus.
    page.mouse.move(*center(pane(page, "first")))
    page.keyboard.press("ControlOrMeta+e")
    expect_zoomed("first", "second")
    page.keyboard.press("ControlOrMeta+e")
    expect_tiled()
    page.keyboard.press("Tab")
    pane(page, "second", "-handle").focus()
    page.keyboard.press("ControlOrMeta+e")
    expect_zoomed("second", "first")
    # A held key's repeats leave the zoom alone.
    page.evaluate(
        """() => window.dispatchEvent(new KeyboardEvent("keydown",
            {key: "e", ctrlKey: true, repeat: true, bubbles: true}))"""
    )
    expect_zoomed("second", "first")

    # Escape closes an open popup first.
    find_gui_row(page, "Choice").get_by_role("combobox").click()
    popup = page.locator('[data-slot="select-content"]')
    expect(popup).to_be_visible()
    page.keyboard.press("Escape")
    expect(popup).to_be_hidden()
    expect_zoomed("second", "first")
    page.locator("body").press("Escape")
    expect_tiled()

    # Hiding the zoomed pane drops its zoom for good.
    pane(page, "first", "-zoom").click()
    expect_zoomed("first", "second")
    first.visible = False
    expect(pane(page, "first")).to_have_count(0)
    expect(pane(page, "second")).to_be_visible()
    first.visible = True
    expect(pane(page, "first")).to_be_visible()
    expect(page.locator("[data-viewport-pane-zoomed]")).to_have_count(0)

    # A title pill and a round zoom button beside it, the size of the panel
    # header's controls, with the pane showing past them.
    handle = pane(page, "first", "-handle")
    for control in (handle, pane(page, "first", "-zoom")):
        radius = control.evaluate("e => parseFloat(getComputedStyle(e).borderTopLeftRadius)")
        assert radius >= box(control)["height"] / 2
    title, zoom = box(handle), box(pane(page, "first", "-zoom"))
    gear = box(page.get_by_role("button", name="Settings", exact=True))
    assert title["height"] == zoom["height"] == zoom["width"] == gear["height"] == 28
    assert zoom["x"] - (title["x"] + title["width"]) == pytest.approx(4, abs=0.5)
    row = box(pane(page, "first", "-title"))
    assert page.evaluate(
        "point => document.elementFromPoint(...point).closest('[data-viewport-pane-title]')"
        " === null",
        [row["x"] + row["width"] / 2, row["y"] + row["height"] / 2],
    )

    # The title's focus ring shows only for the keyboard.
    zoomed = page.locator('[data-viewport-pane-zoomed="true"]')

    def focus() -> list[object]:
        """The focused handle or zoom button's pane, and whether it has a ring."""
        return page.evaluate(
            "() => [document.activeElement.dataset.viewportPaneHandle"
            " ?? document.activeElement.dataset.viewportPaneZoom ?? null,"
            " document.activeElement.matches(':focus-visible')]"
        )

    handle.click()
    assert focus() == ["first", False]
    for toggle, zoomed_count in (
        (handle.dblclick, 1),
        (handle.dblclick, 0),
        (lambda: pane(page, "first", "-zoom").click(), 1),
        (handle.dblclick, 0),
    ):
        toggle()
        expect(zoomed).to_have_count(zoomed_count)
        assert focus() == ["first", False]

    # Shift plus an arrow swaps the clicked pane, which keeps focus. Whether
    # a click's focus shows its ring once keys follow is the browser's call:
    # Chromium's does, Firefox's and Safari's do not.
    handle.click()
    page.keyboard.press("Shift+ArrowRight")
    expect(page.locator("[data-viewport-workspace] > [aria-live]")).to_have_text(
        "Swapped First with Second."
    )
    assert focus()[0] == "first"
    page.keyboard.press("Tab")
    assert focus() == ["first", True]
    assert page.evaluate("document.activeElement.hasAttribute('data-viewport-pane-zoom')")


def test_untitled_panes_are_named_by_kind_and_number(leika_server, leika_page):
    """An untitled pane's drag handle is a round grip like its zoom button,
    and labels and announcements call it by its kind and number among the
    page's panes of that kind; a blank title is no title. A handle's name is
    the pane's, its instructions its description."""
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="blank")
    row.add_pane(pane_id="spaces", title="   ")
    row.add_pane(pane_id="second", title="Second")
    expect(pane(page, "second")).to_be_visible()
    handle, zoom = pane(page, "blank", "-handle"), pane(page, "blank", "-zoom")
    expect(pane(page, "blank")).to_have_attribute("aria-label", "Pane 1")
    expect(zoom).to_have_attribute("aria-label", "Zoom Pane 1")
    expect(handle).to_have_accessible_name("Pane 1")
    expect(handle).to_have_accessible_description(
        "Drag onto another pane to swap with it, or onto its edge to split it."
        " Shift and an arrow key swap with the neighboring pane."
    )
    for grip in (handle, pane(page, "spaces", "-handle")):
        expect(grip.locator("svg")).to_have_count(1)
        expect(grip).to_have_text("")
    assert box(handle) | {"x": 0} == box(zoom) | {"x": 0}
    titled = pane(page, "second", "-handle")
    expect(titled).to_have_accessible_name("Second")
    assert titled.get_attribute("title") is None
    divider = page.locator("[data-viewport-divider]").first
    expect(divider).to_have_attribute("aria-label", "Resize Pane 1 and Pane 2")
    expect(divider).to_have_attribute("aria-valuetext", "Pane 1 33%, Pane 2 33%")
    handle.focus()
    page.keyboard.press("Shift+ArrowRight")
    expect(page.locator("[data-viewport-workspace] > [aria-live]")).to_have_text(
        "Swapped Pane 1 with Pane 2."
    )


@pytest.mark.plotly
def test_plotly_and_viser_renderers_survive_updates_and_zoom(leika_server, leika_page):
    """A Plotly update and a zoom that hides panes keep the plot and the Viser
    iframe mounted. The plot's mode bar hangs below the pane's title row."""
    go = pytest.importorskip("plotly.graph_objects")
    page = leika_page
    row = leika_server.panes.add_row()
    title = "A plot title long enough to reach the mode bar"
    plotly = row.add_plotly(go.Figure(go.Scatter(y=[1, 2, 1])), pane_id="plot", title=title)
    row.add_viser(serve_scene(page, leika_server.url + "/scene"), pane_id="scene", title="Scene")
    row.add_pane(pane_id="other", title="Other")
    plot = pane(page, "plot").locator(".js-plotly-plot")
    expect(plot).to_be_visible(timeout=10_000)
    title_row = box(pane(page, "plot", "-title"))
    assert box(plot.locator(".modebar"))["y"] >= title_row["y"] + title_row["height"]
    covered = plot.locator(".modebar-btn").evaluate_all(
        """buttons => buttons.filter(button => {
          const {left, top, width, height} = button.getBoundingClientRect();
          return !button.contains(document.elementFromPoint(left + width / 2, top + height / 2));
        }).length"""
    )
    assert covered == 0
    plot.evaluate("element => { element.dataset.identity = 'kept'; }")
    iframe = pane(page, "scene", "-content").locator("iframe")
    expect(iframe).to_have_count(1)
    frame = iframe.element_handle().content_frame()
    assert frame is not None
    frame.wait_for_load_state()
    frame.evaluate("() => { window.leikaMarker = 'kept'; }")

    plotly.update(go.Figure(go.Bar(y=[3, 1, 2])))
    page.mouse.move(*center(pane(page, "other")))
    page.keyboard.press("ControlOrMeta+e")
    expect(pane(page, "plot")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(pane(page, "plot")).to_be_visible()
    pane(page, "plot", "-zoom").click()
    expect(pane(page, "scene")).to_be_hidden()
    page.keyboard.press("Escape")

    expect(plot).to_have_attribute("data-identity", "kept", timeout=10_000)
    assert frame.evaluate("() => window.leikaMarker") == "kept"


# Each Plotly plot's mode bar rows, top margin, and the overlays over its plot
# area: mode bar buttons, the figure's title and, in a pane, the title row.
PLOT_OVERLAYS = """root => [...root.querySelectorAll('.js-plotly-plot')].map(plot => {
  const area = plot.querySelector('.nsewdrag').getBoundingClientRect();
  const pane = plot.closest('[data-viewport-pane]');
  const buttons = [...plot.querySelectorAll('.modebar-btn')];
  const overlays = [
    ...buttons, plot.querySelector('.g-gtitle'),
    ...(pane?.querySelectorAll('[data-viewport-pane-title] > *') ?? []),
  ];
  return {
    pane: pane?.dataset.viewportPane ?? null,
    rows: new Set(buttons.map(b => Math.round(b.getBoundingClientRect().top))).size,
    top: Math.round(area.top - plot.getBoundingClientRect().top),
    covering: overlays.filter(o => {
      const b = o.getBoundingClientRect();
      return b.width > 0 && b.right > area.left && b.left < area.right
        && b.bottom > area.top && b.top < area.bottom;
    }).map(o => o.getAttribute('data-title') ?? o.getAttribute('class') ?? o.tagName),
  };
})"""


@pytest.mark.plotly
def test_plotly_pane_overlays_stay_off_the_plot(leika_server, page):
    """A Plotly pane's title row, mode bar and figure title sit above its plot,
    however many rows a narrow pane's mode bar wraps to, at desktop and phone
    sizes. A GUI plot keeps its compact top margin."""
    go = pytest.importorskip("plotly.graph_objects")

    def figure(title=None):
        return go.Figure(go.Scatter(y=[1, 3, 2]), layout={"title": title, "showlegend": True})

    leika_server.gui.add_plotly(figure())
    leika_server.panes.add_plotly(figure("Response"), pane_id="wide", title="Wide")
    row = leika_server.panes.add_row(relative_to="wide", placement="bottom")
    row.add_plotly(figure("Step"), pane_id="titled", title="Titled")
    row.add_plotly(figure(), pane_id="plain", title="A pane title long enough to truncate")
    row.add_plotly(figure(), pane_id="untitled", title="")
    phone = page.context.browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    try:
        for screen in (
            open_leika(page, leika_server.url),
            open_leika(phone.new_page(), leika_server.url),
        ):
            expect(screen.locator("[data-viewport-pane] .nsewdrag")).to_have_count(
                4, timeout=10_000
            )
            plots = []

            def settled():
                plots[:] = screen.locator("body").evaluate(PLOT_OVERLAYS)
                return all(not plot["covering"] for plot in plots)

            wait_until(settled)
            panes = [plot for plot in plots if plot["pane"] is not None]
            assert [plot["top"] for plot in plots if plot["pane"] is None] == [40]
            assert max(plot["rows"] for plot in panes) > 1, plots
    finally:
        phone.close()


@pytest.mark.plotly
def test_a_short_plotly_pane_leaves_out_its_mode_bar_then_waits_for_room(leika_server, page):
    """A Plotly pane too short for a usable plot under its mode bar leaves the
    bar out, and one too small for any plot draws nothing until it has room:
    neither asks Plotly for a layout it cannot fit, so nothing fails."""
    go = pytest.importorskip("plotly.graph_objects")
    errors: list[str] = []
    page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    leika_server.panes.add_plotly(go.Figure(go.Scatter(y=[1, 3, 2])), pane_id="plot", title="Plot")
    plot = pane(page, "plot")

    def overlays():
        return [item for item in page.locator("body").evaluate(PLOT_OVERLAYS) if item["pane"]]

    # The pane is 16px shorter than the window: 94px is no room for a plot.
    page.set_viewport_size({"width": 960, "height": 110})
    open_leika(page, leika_server.url)
    expect(plot).to_be_visible()
    page.wait_for_timeout(1_000)  # Time enough for a draw to fail.
    expect(plot.locator(".nsewdrag")).to_have_count(0)
    expect(plot.get_by_role("status")).to_have_count(0)

    # 164px leaves a usable plot only without the mode bar's room.
    page.set_viewport_size({"width": 960, "height": 180})
    expect(plot.locator(".nsewdrag")).to_have_count(1, timeout=10_000)
    expect(plot.locator(".modebar")).to_have_count(0)
    assert box(plot.locator(".nsewdrag"))["height"] >= 64
    assert [item["covering"] for item in overlays()] == [[]]

    page.set_viewport_size({"width": 960, "height": 400})
    expect(plot.locator(".modebar")).to_have_count(1, timeout=10_000)
    wait_until(lambda: [item["covering"] for item in overlays()] == [[]])
    assert errors == []


def test_compact_panes_share_one_surface(leika_server, page):
    """Compact panes tile the canvas with no gap or inset; a hairline divider
    draws each seam, and zoom fills the whole canvas."""
    page.add_init_script(
        "localStorage.setItem('leika.settings.v4', JSON.stringify({style: 'compact'}))"
    )
    open_leika(page, leika_server.url)
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="left", title="Left")
    row.add_pane(pane_id="top", title="Top")
    leika_server.panes.add_column(relative_to="top").add_pane(pane_id="bottom", title="Bottom")
    expect(pane(page, "bottom")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-leika-style", "compact")
    assert pane_gap(page) == 0

    area = canvas(page)
    left, top, bottom = (box(pane(page, name)) for name in ("left", "top", "bottom"))
    # No outer inset, and neighbors abut.
    assert area == box(page.locator("[data-viewport-workspace]"))
    assert left["x"] == area["x"] and left["y"] == area["y"]
    assert top["x"] + top["width"] == area["x"] + area["width"]
    assert bottom["y"] + bottom["height"] == area["y"] + area["height"]
    assert left["x"] + left["width"] == top["x"]
    assert top["y"] + top["height"] == bottom["y"]
    # Square-cornered and shadowless; Tailwind composes empty shadow layers.
    expect(pane(page, "left")).to_have_css("border-radius", "0px")
    shadows = pane(page, "left").evaluate(
        "e => getComputedStyle(e).boxShadow.split(/,(?![^(]*\\))/).map(s => s.trim())"
    )
    assert all(shadow.endswith("0px 0px 0px 0px") for shadow in shadows), shadows
    # Shorter pills, with the panel header's controls.
    gear = box(page.get_by_role("button", name="Settings", exact=True))
    assert box(pane(page, "left", "-handle"))["height"] == gear["height"] == 24
    # Each seam is one hairline, on its grid line.
    seam = box(page.locator('[data-viewport-divider-direction="row"] > span'))
    assert seam["width"] == 1 and seam["x"] == top["x"]

    pane(page, "left", "-zoom").click()
    expect(pane(page, "left")).to_have_attribute("data-viewport-pane-zoomed", "true")
    rect = box(pane(page, "left"))
    for key in ["x", "y", "width", "height"]:
        assert abs(rect[key] - area[key]) <= 1


# Samples each frame as it is painted: the observer is made after the
# workspace's own, so a frame in which the workspace resizes replaces its
# sample once the panes have answered.
RECORD_PAINTED_FRAMES = """sample => {
  const root = document.querySelector("[data-viewport-workspace]");
  const take = new Function("root", `return (${sample})(root)`);
  const frames = (window.__leikaFrames = []);
  const after = new ResizeObserver(() => {
    if (frames.length > 0) frames[frames.length - 1] = take(root);
  });
  after.observe(root);
  const tick = () => {
    if (window.__leikaFrames !== frames) return after.disconnect();
    frames.push(take(root));
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}"""

# How far the outermost cards sit inside the workspace's edges, less the gap
# they keep from them: zero while the cards fill the workspace.
CARD_INSETS = """root => {
  const area = root.getBoundingClientRect();
  const gap = parseFloat(getComputedStyle(root).getPropertyValue("--leika-pane-gap"));
  const cards = [...root.querySelectorAll("[data-viewport-pane]")]
    .map(card => card.getBoundingClientRect());
  return [
    Math.round(Math.min(...cards.map(card => card.left)) - area.left - gap),
    Math.round(area.right - gap - Math.max(...cards.map(card => card.right))),
  ];
}"""


def record_painted_frames(page: Page, sample: str) -> None:
    page.evaluate(RECORD_PAINTED_FRAMES, sample)
    page.wait_for_function("() => window.__leikaFrames.length > 0")


def painted_frames(page: Page) -> list:
    page.evaluate("() => new Promise(requestAnimationFrame)")
    return page.evaluate("() => [window.__leikaFrames, (window.__leikaFrames = null)][0]")


def test_panes_change_size_with_the_workspace(leika_server, leika_page):
    """With motion on, the cards fill the workspace in every frame while the
    panel is resized, collapsed and expanded: a workspace resize never eases."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="left", title="Left")
    row.add_pane(pane_id="right", title="Right")
    expect(pane(page, "right")).to_be_visible()
    wait_for_layout(page)
    panel = page.get_by_test_id("control-panel")
    before = box(pane(page, "right"))["width"]

    record_painted_frames(page, CARD_INSETS)
    grip = center(page.get_by_test_id("control-panel-resize-right"))
    drag(page, grip, (grip[0] + 120, grip[1]), steps=12)
    page.wait_for_timeout(450)
    panel.locator("[data-leika-panel-drag-space]").click()
    expect(panel).to_have_attribute("data-leika-collapsed", "true")
    page.wait_for_timeout(300)
    expand_docked_panel(page)
    expect(panel).not_to_have_attribute("data-leika-collapsed", "true")
    page.wait_for_timeout(300)
    frames = painted_frames(page)
    # Frames from the whole interaction, over a second of waits alone, even
    # at the 10 a second a loaded runner may paint.
    assert len(frames) > 10
    assert all(abs(left) <= 1 and abs(right) <= 1 for left, right in frames), frames
    # The panel took the drag's width, so the cards did change size.
    assert box(pane(page, "right"))["width"] < before - 50


def test_pointer_zoom_eases_and_keyboard_moves_land_at_once(leika_server, leika_page):
    """With motion on, a zoom from the pointer eases the card while its content
    resizes once, to its new size; a zoom or a swap from the keyboard lands at
    once."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    expect(pane(page, "second")).to_be_visible()
    wait_for_layout(page)
    tiled, zoomed = box(pane(page, "first"))["width"], canvas(page)["width"] - pane_gap(page)
    widths = """root => [root.querySelector('[data-viewport-pane="first"]'),
      root.querySelector('[data-viewport-pane-content="first"]')]
      .map(element => Math.round(element.getBoundingClientRect().width))"""

    def zoom_frames(toggle) -> list[list[int]]:
        record_painted_frames(page, widths)
        toggle()
        page.wait_for_timeout(400)
        return painted_frames(page)

    # The pointer: the card passes through sizes between, and the content
    # takes its new size in the first frame that changes. Slowed, so a busy
    # machine still paints the card mid-way.
    slowed = slow_transitions(page, "[data-viewport-pane]", "1s")
    zoom = pane(page, "first", "-zoom")
    for target in (zoomed, tiled):
        frames = zoom_frames(zoom.click)
        wait_for_layout(page)
        changed = [frame for frame in frames if frame != frames[0]]
        assert any(abs(card - tiled) > 2 and abs(card - zoomed) > 2 for card, _ in changed)
        assert all(abs(content - target) <= 1 for _, content in changed), frames
    slowed.evaluate("style => style.remove()")

    # Cards move, and the panes a zoom hides fade, on Leika's one curve.
    curves = pane(page, "second").evaluate(
        """card => {
          const style = getComputedStyle(card);
          const curves = style.transitionTimingFunction.split(/,\\s*(?![^(]*\\))/);
          return Object.fromEntries(
            style.transitionProperty.split(", ").map((name, i) => [name, curves[i]]));
        }"""
    )
    eased = {curves[name] for name in ("left", "top", "width", "height", "opacity")}
    assert eased == {"cubic-bezier(0.23, 1, 0.32, 1)"}, curves

    # The keyboard: every frame shows the old size or the new one.
    page.mouse.move(*center(pane(page, "first")))
    for key, target in (("ControlOrMeta+e", zoomed), ("Escape", tiled)):
        frames = zoom_frames(lambda key=key: page.keyboard.press(key))
        assert {card for card, _ in frames[1:]} >= {round(target)}
        assert all(abs(card - tiled) <= 1 or abs(card - zoomed) <= 1 for card, _ in frames), frames

    left = box(pane(page, "first"))["x"]
    record_painted_frames(
        page,
        """root => Math.round(root.querySelector('[data-viewport-pane="first"]')
          .getBoundingClientRect().left)""",
    )
    pane(page, "first", "-handle").focus()
    page.keyboard.press("Shift+ArrowRight")
    expect(page.locator("[data-viewport-workspace] > [aria-live]")).to_have_text(
        "Swapped First with Second."
    )
    page.wait_for_timeout(300)
    frames = painted_frames(page)
    moved = box(pane(page, "first"))["x"]
    assert moved > left + 100
    assert set(frames) <= {round(left), round(moved)}, frames


def test_a_page_switch_shows_the_new_pages_dividers_in_place(leika_server, leika_page):
    """With motion on, the next page's divider appears where it belongs rather
    than easing over from the previous page's."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="left", title="Left")
    row.add_pane(pane_id="right", title="Right")
    column = leika_server.pages.add("Other", page_id="other").panes.add_column()
    column.add_pane(pane_id="top", title="Top")
    column.add_pane(pane_id="bottom", title="Bottom")
    expect(page.locator('[data-viewport-divider-direction="row"]')).to_be_visible()
    wait_for_layout(page)
    record_painted_frames(
        page,
        """root => {
          const divider = root.querySelector("[data-viewport-divider]");
          if (divider === null) return null;
          const {x, y, width, height} = divider.getBoundingClientRect();
          return [x, y, width, height].map(Math.round);
        }""",
    )
    page.locator("[data-leika-page-menu]").click()
    page.get_by_role("option", name="Other", exact=True).click()
    expect(page.locator('[data-viewport-divider-direction="column"]')).to_be_visible()
    page.wait_for_timeout(300)
    frames = painted_frames(page)
    assert len({tuple(frame) for frame in frames if frame is not None}) == 2, frames
