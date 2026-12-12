from __future__ import annotations

import re

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import box, center, drag, find_gui_row, open_leika


def pane(page: Page, pane_id: str, part: str = "") -> Locator:
    return page.locator(f'[data-viewport-pane{part}="{pane_id}"]')


def canvas(page: Page) -> dict[str, float]:
    return box(page.locator("[data-viewport-grid-canvas]"))


def pane_gap(page: Page) -> float:
    """The chrome gap between panes in the workspace's current pane style."""
    return page.locator("[data-viewport-workspace]").evaluate(
        "e => parseFloat(getComputedStyle(e).getPropertyValue('--leika-pane-gap'))"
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
    image.evaluate("element => { element.dataset.leikaImageIdentity = 'kept'; }")
    left.title = "Updated left"
    left.fit = "fill"
    left.update(np.full((24, 32, 3), 127, dtype=np.uint8))
    expect(pane(page, "left", "-title")).to_have_text("Updated left")
    expect(image).to_have_css("object-fit", "cover")
    expect(image).not_to_have_attribute("src", old_source or "")
    expect(renderer_images).to_have_count(1)
    expect(image).to_have_attribute("data-leika-image-identity", "kept")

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
    workspace = canvas(page)
    dimension = "width" if direction == "row" else "height"
    gap = pane_gap(page)

    def first_slot() -> float:
        # A card is its grid slot less half a gap on each side.
        return box(pane(page, "first"))[dimension] + gap

    assert abs(box(pane(page, "first"))[dimension] - box(pane(page, "second"))[dimension]) <= 1
    assert abs(first_slot() - workspace[dimension] / 2) <= 1

    divider.focus()
    divider.press("ArrowRight" if direction == "row" else "ArrowDown")
    expect(divider).to_have_attribute("aria-valuenow", "31")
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


def test_zoom_fills_the_canvas_and_restores(leika_server, leika_page):
    """Zoom is browser-local: the header button, a header double-click and
    Mod+E toggle it, and Escape restores unless a popup takes the key. Header
    focus rings show only for the keyboard."""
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

    # The floating control panel covers the right pane's header buttons.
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
    # last and a pane's header has focus.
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

    # No strip: a title pill and a round zoom button beside it, the size of
    # the panel header's, with the pane showing past them.
    header = pane(page, "first", "-handle")
    for chip in (header, pane(page, "first", "-zoom")):
        radius = chip.evaluate("e => parseFloat(getComputedStyle(e).borderTopLeftRadius)")
        assert radius >= box(chip)["height"] / 2
    title, zoom = box(header), box(pane(page, "first", "-zoom"))
    gear = box(page.get_by_role("button", name="Settings", exact=True))
    assert title["height"] == zoom["height"] == zoom["width"] == gear["height"] == 28
    assert zoom["x"] - (title["x"] + title["width"]) == pytest.approx(4, abs=0.5)
    strip = box(pane(page, "first", "-header"))
    assert page.evaluate(
        "point => document.elementFromPoint(...point).closest('[data-viewport-pane-header]')"
        " === null",
        [strip["x"] + strip["width"] / 2, strip["y"] + strip["height"] / 2],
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

    header.click()
    assert focus() == ["first", False]
    for toggle, zoomed_count in (
        (header.dblclick, 1),
        (header.dblclick, 0),
        (lambda: pane(page, "first", "-zoom").click(), 1),
        (header.dblclick, 0),
    ):
        toggle()
        expect(zoomed).to_have_count(zoomed_count)
        assert focus() == ["first", False]

    # Shift plus an arrow swaps the clicked pane and shows where focus is.
    header.click()
    page.keyboard.press("Shift+ArrowRight")
    expect(page.locator("[data-viewport-workspace] > [aria-live]")).to_have_text(
        "Swapped First with Second."
    )
    assert focus() == ["first", True]
    page.keyboard.press("Tab")
    assert focus() == ["first", True]
    assert page.evaluate("document.activeElement.hasAttribute('data-viewport-pane-zoom')")


@pytest.mark.plotly
def test_plotly_and_viser_renderers_survive_updates_and_zoom(leika_server, leika_page):
    """A Plotly update and a zoom that hides panes keep the plot and the Viser
    iframe mounted."""
    go = pytest.importorskip("plotly.graph_objects")
    page = leika_page
    row = leika_server.panes.add_row()
    plotly = row.add_plotly(go.Figure(go.Scatter(y=[1, 2, 1])), pane_id="plot", title="Plot")
    # Hermetic: a same-origin Viser target, whose window can carry a marker.
    row.add_viser(leika_server.url, pane_id="scene", title="Scene")
    row.add_pane(pane_id="other", title="Other")
    plot = pane(page, "plot").locator(".js-plotly-plot")
    expect(plot).to_be_visible(timeout=10_000)
    plot.evaluate("element => { element.dataset.leikaIdentity = 'kept'; }")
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

    expect(plot).to_have_attribute("data-leika-identity", "kept", timeout=10_000)
    assert frame.evaluate("() => window.leikaMarker") == "kept"


def test_compact_panes_share_one_surface(leika_server, page):
    """Compact panes tile the canvas with no gap or inset; a hairline divider
    draws each seam, and zoom fills the whole canvas."""
    page.add_init_script(
        "localStorage.setItem('leika.settings.v4', JSON.stringify({paneStyle: 'compact'}))"
    )
    open_leika(page, leika_server.url)
    row = leika_server.panes.add_row()
    row.add_pane(pane_id="left", title="Left")
    row.add_pane(pane_id="top", title="Top")
    leika_server.panes.add_column(relative_to="top").add_pane(pane_id="bottom", title="Bottom")
    expect(pane(page, "bottom")).to_be_visible()
    expect(page.locator("[data-viewport-workspace]")).to_have_attribute(
        "data-viewport-pane-style", "compact"
    )
    assert pane_gap(page) == 0

    area = canvas(page)
    left, top, bottom = (box(pane(page, name)) for name in ("left", "top", "bottom"))
    # No outer inset, and neighbours abut.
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
    # Shorter pills, with the panel header's.
    assert box(pane(page, "left", "-header"))["height"] == 32
    assert box(pane(page, "left", "-handle"))["height"] == 24
    # Each seam is one hairline, on its grid line.
    seam = box(page.locator('[data-viewport-divider-direction="row"] > span'))
    assert seam["width"] == 1 and seam["x"] == top["x"]

    pane(page, "left", "-zoom").click()
    expect(pane(page, "left")).to_have_attribute("data-viewport-pane-zoomed", "true")
    rect = box(pane(page, "left"))
    for key in ["x", "y", "width", "height"]:
        assert abs(rect[key] - area[key]) <= 1
