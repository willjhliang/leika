from __future__ import annotations

import re

import numpy as np
import pytest
from playwright.sync_api import Page, expect

import leika

from .utils import box, find_gui_row

CANVAS = "[data-viewport-grid-canvas]"


def pane_gap(page: Page) -> float:
    """The chrome gap between panes in the workspace's current pane style."""
    return page.locator("[data-viewport-workspace]").evaluate(
        "e => parseFloat(getComputedStyle(e).getPropertyValue('--leika-pane-gap'))"
    )


def test_image_panes_tile_resize_persist_and_update(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    row = leika_server.panes.add_row()
    left = row.add_image(np.zeros((24, 32, 3), dtype=np.uint8), pane_id="left", title="Left")
    row.add_image(np.full((24, 32, 3), 255, dtype=np.uint8), pane_id="right", title="Right")
    left_selector = '[data-viewport-pane="left"]'
    right_selector = '[data-viewport-pane="right"]'
    expect(leika_page.locator(left_selector)).to_be_visible(timeout=5_000)
    expect(leika_page.locator(right_selector)).to_be_visible(timeout=5_000)
    assert leika_page.locator('[data-viewport-pane="scene"]').count() == 0

    left_box = box(leika_page, left_selector)
    right_box = box(leika_page, right_selector)
    gap = pane_gap(leika_page)
    assert gap == 8
    assert abs(left_box["y"] - right_box["y"]) < 2
    assert abs(left_box["height"] - right_box["height"]) < 2
    assert abs(right_box["x"] - (left_box["x"] + left_box["width"]) - gap) < 2
    # The same gap separates the cards from the edge of the canvas.
    canvas = box(leika_page, CANVAS)
    assert abs(left_box["x"] - canvas["x"] - gap / 2) < 1

    image = leika_page.locator(left_selector).locator("img")
    expect(image).to_have_attribute("src", re.compile(r"^blob:"))
    expect(
        leika_page.locator(
            '[data-viewport-pane-content="left"] > [data-viewport-pane-renderer] > img'
        )
    ).to_have_count(1)
    old_source = image.get_attribute("src")
    image.evaluate("element => { element.dataset.leikaImageIdentity = 'kept'; }")
    left.title = "Updated left"
    left.fit = "fill"
    left.update(np.full((24, 32, 3), 127, dtype=np.uint8))
    expect(leika_page.locator('[data-viewport-pane-title="left"]')).to_have_text("Updated left")
    expect(image).to_have_css("object-fit", "cover")
    expect(image).not_to_have_attribute("src", old_source or "")
    expect(
        leika_page.locator(
            '[data-viewport-pane-content="left"] > [data-viewport-pane-renderer] > img'
        )
    ).to_have_count(1)
    expect(image).to_have_attribute("data-leika-image-identity", "kept")

    divider = leika_page.locator('[data-viewport-divider-direction="row"]').first
    divider_bounds = divider.bounding_box()
    assert divider_bounds is not None
    before = box(leika_page, left_selector)["width"]
    x = divider_bounds["x"] + divider_bounds["width"] / 2
    y = divider_bounds["y"] + divider_bounds["height"] / 2
    leika_page.mouse.move(x, y)
    leika_page.mouse.down()
    leika_page.mouse.move(x + 70, y, steps=8)
    leika_page.mouse.up()
    after = box(leika_page, left_selector)["width"]
    assert after > before + 20

    leika_page.reload()
    expect(leika_page.locator(left_selector)).to_be_visible(timeout=10_000)
    restored = box(leika_page, left_selector)["width"]
    assert abs(restored - after) < 3

    left.visible = False
    expect(leika_page.locator(left_selector)).to_have_count(0)
    left.visible = True
    expect(leika_page.locator(left_selector)).to_be_visible(timeout=5_000)
    left.remove()
    expect(leika_page.locator(left_selector)).to_have_count(0)
    assert page_errors == []


@pytest.mark.parametrize("direction", ["row", "column"])
@pytest.mark.parametrize("viewport", [(960, 700), (1200, 520), (650, 950)])
def test_dividers_snap_to_sixtieths_of_each_workspace_axis(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
    direction: str,
    viewport: tuple[int, int],
) -> None:
    page = leika_page
    page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
    container = (
        leika_server.panes.add_row() if direction == "row" else leika_server.panes.add_column()
    )
    container.add_pane(pane_id="first", title="First")
    container.add_pane(pane_id="second", title="Second")
    first = '[data-viewport-pane="first"]'
    second = '[data-viewport-pane="second"]'
    expect(page.locator(second)).to_be_visible()
    divider = page.locator(f'[data-viewport-divider-direction="{direction}"]')
    expect(divider).to_have_attribute("aria-valuenow", "30")
    workspace = box(page, CANVAS)
    dimension = "width" if direction == "row" else "height"
    gap = pane_gap(page)

    def first_slot() -> float:
        # A card is its grid slot less half a gap on each side.
        return box(page, first)[dimension] + gap

    assert abs(box(page, first)[dimension] - box(page, second)[dimension]) <= 1
    assert abs(first_slot() - workspace[dimension] / 2) <= 1

    divider.focus()
    divider.press("ArrowRight" if direction == "row" else "ArrowDown")
    expect(divider).to_have_attribute("aria-valuenow", "31")
    assert abs(first_slot() - workspace[dimension] * 31 / 60) <= 1
    divider.press("Shift+ArrowLeft" if direction == "row" else "Shift+ArrowUp")
    expect(divider).to_have_attribute("aria-valuenow", "27")
    assert abs(first_slot() - workspace[dimension] * 27 / 60) <= 1

    # Hover waits for the divider's CSS transition to settle before measuring
    # the grab point for the subsequent raw mouse gesture.
    divider.hover()
    bounds = divider.bounding_box()
    assert bounds is not None
    x = bounds["x"] + bounds["width"] / 2
    y = bounds["y"] + bounds["height"] / 2
    # Grab off-center, inside the gap: resizing must preserve the pointer's
    # offset from the line.
    if direction == "row":
        x += 2
        target_x, target_y = workspace["x"] + workspace["width"] * 0.75 + 2, y
    else:
        y += 2
        target_x, target_y = x, workspace["y"] + workspace["height"] * 0.75 + 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(target_x, target_y, steps=8)
    page.mouse.up()
    expect(divider).to_have_attribute("aria-valuenow", "45")
    assert abs(first_slot() - workspace[dimension] * 0.75) <= 1
    assert page_errors == []


def test_row_below_a_pane_divides_equally(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    leika_server.panes.add_pane(pane_id="scene", title="Scene")
    row = leika_server.panes.add_row(relative_to="scene", placement="bottom")
    for index in range(3):
        row.add_pane(pane_id=f"camera-{index}", title=f"Camera {index}")
    cameras = [f'[data-viewport-pane="camera-{index}"]' for index in range(3)]
    expect(leika_page.locator(cameras[-1])).to_be_visible()
    scene = box(leika_page, '[data-viewport-pane="scene"]')
    boxes = [box(leika_page, camera) for camera in cameras]
    gap = pane_gap(leika_page)
    assert all(abs(b["y"] - scene["y"] - scene["height"] - gap) < 3 for b in boxes)
    # Each card is a third of the scene's slot, less the gap.
    assert all(abs(b["width"] - (scene["width"] + gap) / 3 + gap) < 3 for b in boxes)
    assert page_errors == []


def test_pane_drop_preview_matches_committed_vertical_split(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    expect(page.locator('[data-viewport-pane="second"]')).to_be_visible()
    header = box(page, '[data-viewport-pane-header="first"]')
    target = box(page, '[data-viewport-pane="second"]')
    page.mouse.move(header["x"] + header["width"] / 2, header["y"] + header["height"] / 2)
    page.mouse.down()
    page.mouse.move(
        target["x"] + target["width"] / 2,
        target["y"] + target["height"] * 0.9,
        steps=8,
    )
    hint = '[data-viewport-drop-hint="split"]'
    expect(page.locator(hint)).to_be_visible()
    preview = box(page, hint)
    workspace = box(page, CANVAS)
    gap = pane_gap(page)
    # The preview is the card the pane would become: its slot is the lower
    # half of the canvas, less half a gap all round.
    assert abs(preview["y"] - workspace["y"] - workspace["height"] / 2 - gap / 2) <= 1
    assert abs(preview["height"] - workspace["height"] / 2 + gap) <= 1
    page.mouse.up()
    expect(page.locator(hint)).to_have_count(0)
    actual = box(page, '[data-viewport-pane="first"]')
    for key in ["x", "y", "width", "height"]:
        assert abs(actual[key] - preview[key]) <= 1
    assert page_errors == []


@pytest.mark.plotly
def test_plotly_pane_updates_without_remount(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    go = pytest.importorskip("plotly.graph_objects")
    handle = leika_server.panes.add_plotly(
        go.Figure(go.Scatter(y=[1, 2, 1])), pane_id="plot", title="Plot"
    )
    pane = leika_page.locator('[data-viewport-pane="plot"]')
    expect(pane).to_be_visible(timeout=10_000)
    plot = pane.locator(".js-plotly-plot")
    expect(plot).to_be_visible(timeout=10_000)
    plot.evaluate("element => { element.dataset.leikaIdentity = 'kept'; }")

    handle.update(go.Figure(go.Bar(y=[3, 1, 2])))
    expect(plot).to_have_attribute("data-leika-identity", "kept", timeout=10_000)
    assert page_errors == []


def test_zoom_fills_the_canvas_and_restores(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """Zoom is browser-local: the header button, a header double-click and
    Mod+E toggle it, and Escape restores unless a popup takes the key."""
    page = leika_page
    leika_server.gui.add_dropdown("Choice", options=("alpha", "beta"))
    row = leika_server.panes.add_row()
    first = row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    first_pane = page.locator('[data-viewport-pane="first"]')
    second_pane = page.locator('[data-viewport-pane="second"]')
    expect(second_pane).to_be_visible()
    tiled = box(page, '[data-viewport-pane="first"]')
    dividers = page.locator("[data-viewport-divider]")
    expect(dividers).to_have_count(1)

    def expect_zoomed(pane: str, other: str) -> None:
        zoomed = page.locator(f'[data-viewport-pane="{pane}"]')
        expect(zoomed).to_have_attribute("data-viewport-pane-zoomed", "true")
        expect(page.locator(f'[data-viewport-pane="{other}"]')).to_be_hidden()
        expect(page.locator(f'[data-viewport-pane-zoom="{pane}"]')).to_have_attribute(
            "aria-pressed", "true"
        )
        expect(dividers).to_have_count(0)
        canvas = box(page, CANVAS)
        rect = zoomed.bounding_box()
        assert rect is not None
        gap = pane_gap(page)
        for key in ["x", "y"]:
            assert abs(rect[key] - canvas[key] - gap / 2) <= 1
        for key in ["width", "height"]:
            assert abs(rect[key] - canvas[key] + gap) <= 1

    def expect_tiled() -> None:
        expect(page.locator("[data-viewport-pane-zoomed]")).to_have_count(0)
        expect(first_pane).to_be_visible()
        expect(second_pane).to_be_visible()
        expect(dividers).to_have_count(1)
        restored = box(page, '[data-viewport-pane="first"]')
        for key in ["x", "y", "width", "height"]:
            assert abs(restored[key] - tiled[key]) <= 1

    # The header button, then Escape. (The floating control panel covers the
    # right pane's header buttons.)
    page.locator('[data-viewport-pane-zoom="first"]').click()
    expect_zoomed("first", "second")
    # Rearranging is off while zoomed: a header drag previews nothing.
    header = box(page, '[data-viewport-pane-header="first"]')
    page.mouse.move(header["x"] + 40, header["y"] + header["height"] / 2)
    page.mouse.down()
    page.mouse.move(header["x"] + 40, header["y"] + 300, steps=8)
    expect(page.locator("[data-viewport-drop-hint]")).to_have_count(0)
    expect(page.locator("[data-viewport-drag-indicator]")).to_have_count(0)
    page.mouse.up()
    page.keyboard.press("Escape")
    expect_tiled()

    # A double-click on the header toggles it both ways.
    page.locator('[data-viewport-pane-header="second"]').dblclick(position={"x": 60, "y": 10})
    expect_zoomed("second", "first")
    page.locator('[data-viewport-pane-header="second"]').dblclick(position={"x": 60, "y": 10})
    expect_tiled()

    # Mod+E acts on the pane under the pointer...
    target = box(page, '[data-viewport-pane="first"]')
    page.mouse.move(target["x"] + target["width"] / 2, target["y"] + target["height"] / 2)
    page.keyboard.press("ControlOrMeta+e")
    expect_zoomed("first", "second")
    page.keyboard.press("ControlOrMeta+e")
    expect_tiled()
    # ...unless the keyboard was used last and a pane's header has focus.
    page.keyboard.press("Tab")
    page.locator('[data-viewport-pane-handle="second"]').focus()
    page.keyboard.press("ControlOrMeta+e")
    expect_zoomed("second", "first")
    # A held key's repeats leave the zoom alone.
    page.evaluate(
        """() => window.dispatchEvent(new KeyboardEvent("keydown",
            {key: "e", ctrlKey: true, repeat: true, bubbles: true}))"""
    )
    expect_zoomed("second", "first")

    # Escape closes an open popup first and leaves the zoom alone.
    find_gui_row(page, "Choice").get_by_role("combobox").click()
    popup = page.locator('[data-slot="select-content"]')
    expect(popup).to_be_visible()
    page.keyboard.press("Escape")
    expect(popup).to_be_hidden()
    expect_zoomed("second", "first")
    page.locator("body").press("Escape")
    expect_tiled()

    # Hiding the zoomed pane drops its zoom for good.
    page.locator('[data-viewport-pane-zoom="first"]').click()
    expect_zoomed("first", "second")
    first.visible = False
    expect(first_pane).to_have_count(0)
    expect(second_pane).to_be_visible()
    first.visible = True
    expect(first_pane).to_be_visible()
    expect(page.locator("[data-viewport-pane-zoomed]")).to_have_count(0)
    assert page_errors == []


def test_header_focus_ring_shows_only_for_the_keyboard(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """A click focuses a header like any pointer focus, without a ring; using
    the keyboard on it then shows one."""
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="first", title="First")
    row.add_pane(pane_id="second", title="Second")
    header = page.locator('[data-viewport-pane-header="first"]')
    zoomed = page.locator('[data-viewport-pane-zoomed="true"]')
    expect(page.locator('[data-viewport-pane="second"]')).to_be_visible()
    # Left of the floating control panel, which covers the right of the
    # canvas's top edge.
    grip = {"x": 60, "y": 16}

    def focus() -> list[object]:
        """The focused handle or zoom button's pane, and whether it has a ring."""
        return page.evaluate(
            "() => [document.activeElement.dataset.viewportPaneHandle"
            " ?? document.activeElement.dataset.viewportPaneZoom ?? null,"
            " document.activeElement.matches(':focus-visible')]"
        )

    header.click(position=grip)
    assert focus() == ["first", False]
    header.dblclick(position=grip)
    expect(zoomed).to_have_count(1)
    assert focus() == ["first", False]
    header.dblclick(position=grip)
    expect(zoomed).to_have_count(0)
    assert focus() == ["first", False]
    page.locator('[data-viewport-pane-zoom="first"]').click()
    expect(zoomed).to_have_count(1)
    assert focus() == ["first", False]
    header.dblclick(position=grip)
    expect(zoomed).to_have_count(0)
    assert focus() == ["first", False]

    # Shift plus an arrow swaps the clicked pane and shows where focus is.
    header.click(position=grip)
    page.keyboard.press("Shift+ArrowRight")
    expect(page.locator("[data-viewport-workspace] > [aria-live]")).to_have_text(
        "Swapped First with Second."
    )
    assert focus() == ["first", True]
    # Tab moves on to the pane's zoom button, ring and all.
    page.keyboard.press("Tab")
    assert focus() == ["first", True]
    assert page.evaluate("document.activeElement.hasAttribute('data-viewport-pane-zoom')")
    assert page_errors == []


@pytest.mark.plotly
def test_zoom_keeps_hidden_renderers_mounted(
    leika_server: leika.Server,
    leika_page: Page,
    page_errors: list[str],
) -> None:
    """Panes hidden behind a zoom keep their Plotly plot and Viser iframe."""
    go = pytest.importorskip("plotly.graph_objects")
    page = leika_page
    row = leika_server.panes.add_row()
    row.add_plotly(go.Figure(go.Scatter(y=[1, 2, 1])), pane_id="plot", title="Plot")
    # Hermetic: the Viser target is this Leika server, so the iframe is
    # same-origin and its window can carry a marker.
    row.add_viser(leika_server.url, pane_id="scene", title="Scene")
    row.add_pane(pane_id="other", title="Other")
    plot = page.locator('[data-viewport-pane="plot"] .js-plotly-plot')
    expect(plot).to_be_visible(timeout=10_000)
    plot.evaluate("element => { element.dataset.leikaIdentity = 'kept'; }")
    iframe = page.locator('[data-viewport-pane-content="scene"] iframe')
    expect(iframe).to_have_count(1)
    frame = iframe.element_handle().content_frame()
    assert frame is not None
    frame.wait_for_load_state()
    frame.evaluate("() => { window.leikaMarker = 'kept'; }")

    other = box(page, '[data-viewport-pane="other"]')
    page.mouse.move(other["x"] + other["width"] / 2, other["y"] + other["height"] / 2)
    page.keyboard.press("ControlOrMeta+e")
    expect(page.locator('[data-viewport-pane="plot"]')).to_be_hidden()
    page.keyboard.press("Escape")
    expect(page.locator('[data-viewport-pane="plot"]')).to_be_visible()
    page.locator('[data-viewport-pane-zoom="plot"]').click()
    expect(page.locator('[data-viewport-pane="scene"]')).to_be_hidden()
    page.keyboard.press("Escape")

    expect(plot).to_have_attribute("data-leika-identity", "kept")
    assert frame.evaluate("() => window.leikaMarker") == "kept"
    assert page_errors == []


def test_compact_panes_share_one_surface(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """Compact panes tile the canvas with no gap or inset; a hairline divider
    draws each seam, and zoom fills the whole canvas."""
    page.add_init_script(
        "localStorage.setItem('leika.settings.v3', JSON.stringify({paneStyle: 'compact'}))"
    )
    page.goto(leika_server.url)
    page.wait_for_selector('[data-viewport-workspace][aria-busy="false"]', timeout=15_000)
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="left", title="Left")
    row.add_pane(pane_id="top", title="Top")
    leika_server.panes.add_column(relative_to="top").add_pane(pane_id="bottom", title="Bottom")
    expect(page.locator('[data-viewport-pane="bottom"]')).to_be_visible()
    expect(page.locator("[data-viewport-workspace]")).to_have_attribute(
        "data-viewport-pane-style", "compact"
    )
    assert pane_gap(page) == 0

    canvas = box(page, CANVAS)
    workspace = box(page, "[data-viewport-workspace]")
    left = box(page, '[data-viewport-pane="left"]')
    top = box(page, '[data-viewport-pane="top"]')
    bottom = box(page, '[data-viewport-pane="bottom"]')
    # No outer inset: the surface fills the workspace edge to edge...
    assert canvas == workspace
    assert left["x"] == canvas["x"] and left["y"] == canvas["y"]
    assert top["x"] + top["width"] == canvas["x"] + canvas["width"]
    assert bottom["y"] + bottom["height"] == canvas["y"] + canvas["height"]
    # ...and neighbours abut, with no gap.
    assert left["x"] + left["width"] == top["x"]
    assert top["y"] + top["height"] == bottom["y"]
    # A square-cornered, shadowless pane on the shared card surface.
    left_pane = page.locator('[data-viewport-pane="left"]')
    expect(left_pane).to_have_css("border-radius", "0px")
    # Tailwind always composes its ring and shadow layers; all of them are empty.
    shadows = left_pane.evaluate(
        "e => getComputedStyle(e).boxShadow.split(/,(?![^(]*\\))/).map(s => s.trim())"
    )
    assert all(shadow.endswith("0px 0px 0px 0px") for shadow in shadows), shadows
    assert box(page, '[data-viewport-pane-header="left"]')["height"] == 24

    # Each seam is one hairline, on its grid line.
    seam = page.locator('[data-viewport-divider-direction="row"] > span')
    seam_box = seam.bounding_box()
    assert seam_box is not None
    assert seam_box["width"] == 1 and seam_box["x"] == top["x"]

    page.locator('[data-viewport-pane-zoom="left"]').click()
    zoomed = page.locator('[data-viewport-pane="left"]')
    expect(zoomed).to_have_attribute("data-viewport-pane-zoomed", "true")
    rect = zoomed.bounding_box()
    assert rect is not None
    for key in ["x", "y", "width", "height"]:
        assert abs(rect[key] - canvas[key]) <= 1
    assert page_errors == []
