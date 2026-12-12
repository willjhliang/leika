"""Empty slots, loading states and renderer transitions preserve the browser workspace."""

import re

import numpy as np
import pytest
from playwright.sync_api import expect

from .utils import CLIP, VIDEOS, box


def geometry(page):
    return page.locator("[data-viewport-pane]").evaluate_all(
        """els => Object.fromEntries(els.map(e => {
          const r = e.getBoundingClientRect();
          return [e.dataset.viewportPane, [r.x, r.y, r.width, r.height]];
        }))"""
    )


def test_empty_slots_release_players_and_keep_layout_on_replay(
    leika_server, leika_page, page_errors
):
    page, server = leika_page, leika_server
    server.gui.add_video_controls(sync_group="episode")
    grid = server.panes.add_grid(columns=2)
    panes = [grid.add_pane(pane_id=f"slot-{i}", title=f"Camera {i}") for i in range(4)]
    expect(page.locator("[data-viewport-pane]")).to_have_count(4)
    expect(page.locator("video")).to_have_count(0)
    play = page.get_by_role("button", name="Play", exact=True)
    expect(play).to_be_disabled()
    baseline = geometry(page)
    assert baseline["slot-0"][1] == baseline["slot-1"][1]
    assert baseline["slot-2"][1] == baseline["slot-3"][1] > baseline["slot-0"][1]
    for pane in reversed(panes[:3]):
        pane.set_video(CLIP, sync_group="episode", fps=10)
    page.wait_for_function(
        f"{VIDEOS}.length === 3 && {VIDEOS}.every(v => v.readyState >= 3 && !v.paused)"
    )
    empty = page.locator('[data-viewport-pane="slot-3"]')
    empty.hover()
    expect(empty.locator("[data-viewport-pane-renderer] > *")).to_have_count(0)
    page.get_by_role("button", name="Pause", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused)")
    page.evaluate('window.retired = document.querySelector("video")')
    panes[0].clear()
    expect(page.locator("video")).to_have_count(2)
    page.wait_for_function("!window.retired.isConnected && window.retired.paused")
    panes[0].set_image(np.full((30, 40, 3), 127, np.uint8))
    expect(page.locator('[data-viewport-pane="slot-0"] img')).to_have_count(1)
    assert geometry(page) == baseline

    # A fresh browser has no saved layout, and content published in reverse
    # must not reorder the grid's declaration on the initial replay.
    context = page.context.browser.new_context(
        viewport={"width": 960, "height": 700}, reduced_motion="reduce"
    )
    try:
        fresh = context.new_page()
        fresh.on("pageerror", lambda error: page_errors.append(str(error)))
        fresh.goto(server.url)
        expect(fresh.locator("[data-viewport-pane]")).to_have_count(4)
        expect(fresh.locator("video")).to_have_count(2)
        assert geometry(fresh) == baseline
        fresh.reload()
        expect(fresh.locator("video")).to_have_count(2)
        assert geometry(fresh) == baseline
    finally:
        context.close()
    for pane in panes:
        pane.clear()
    expect(page.locator("video, [data-viewport-pane] img")).to_have_count(0)
    expect(play).to_be_disabled()
    assert geometry(page) == baseline


def test_clear_releases_iframe_and_preserves_loading_bindings(leika_server, leika_page):
    page, server = leika_page, leika_server
    page.route(
        "https://pane.example.test/**",
        lambda route: route.fulfill(body="<html>Scene</html>", content_type="text/html"),
    )
    selection = server.gui.add_checkbox("Selection", initial_value=False)
    pane = server.panes.add_pane(pane_id="preview", title="Preview")
    pane.invalidate_on(selection)
    pane.set_viser("https://pane.example.test/")
    expect(page.locator("iframe")).to_have_count(1)
    page.evaluate('window.retired = document.querySelector("iframe")')
    pane.clear(loading="Preparing")
    expect(page.locator("iframe")).to_have_count(0)
    expect(page.get_by_text("Preparing", exact=True)).to_be_visible()
    assert page.evaluate("!window.retired.isConnected")
    pane.set_video(CLIP, loading=False)
    page.wait_for_function('document.querySelector("video")?.readyState >= 3')

    selection.on_update(lambda _: pane.clear(loading="Waiting"))
    page.get_by_role("checkbox", name="Selection", exact=True).click()
    expect(page.locator("video")).to_have_count(0)
    expect(page.get_by_text("Waiting", exact=True)).to_be_visible()
    pane.set_image(np.zeros((10, 12, 3), np.uint8), loading=False)
    expect(page.locator('[data-viewport-pane="preview"] img')).to_be_visible()
    expect(page.get_by_text("Waiting", exact=True)).to_have_count(0)


def test_pane_loading_overlays_content_without_changing_layout_or_remounting(
    leika_server, leika_page
):
    handle = leika_server.panes.add_image(
        np.zeros((12, 16, 3), dtype=np.uint8), pane_id="video", title="Video", loading=True
    )
    pane = leika_page.locator('[data-viewport-pane="video"]')
    image = pane.locator("img")
    overlay = pane.locator("[data-viewport-pane-loading]")
    renderer = pane.locator("[data-viewport-pane-renderer]")
    expect(pane).to_have_attribute("aria-busy", "true")
    # A live region reads its text: with no message, "Loading…" for screen
    # readers alone.
    expect(overlay).to_have_role("status")
    expect(overlay).to_have_text("Loading…")
    expect(overlay.get_by_text("Loading…")).to_have_class(re.compile(r"\bsr-only\b"))
    expect(image).to_have_count(1)
    before = box(pane)
    image.evaluate("element => { element.dataset.identity = 'kept'; }")

    # The renderer is its own low stacking context, so a library's very high
    # z-index content cannot escape over the loading overlay.
    expect(renderer).to_have_css("z-index", "0")
    renderer.evaluate(
        """element => {
          const content = document.createElement("button");
          Object.assign(content.style, {position: "absolute", inset: "0", zIndex: "2147483647"});
          element.append(content);
        }"""
    )
    assert overlay.evaluate(
        """element => {
          const bounds = element.getBoundingClientRect();
          return element.contains(document.elementFromPoint(
            bounds.left + bounds.width / 2, bounds.top + bounds.height / 2));
        }"""
    )
    renderer.evaluate("element => element.lastElementChild.remove()")

    handle.loading = "Indexing · 2,048 frames"
    expect(overlay).to_have_text("Indexing · 2,048 frames")
    # A long message wraps, even within a path, inside the pane.
    path = "/mnt/datasets/" + "episode_2025-09-14_IMG_183022_HDR_portrait_edited" * 6 + ".npz"
    handle.loading = f"Loading {path}"
    expect(overlay).to_contain_text(path)
    assert overlay.evaluate("element => element.scrollWidth <= element.clientWidth")
    assert box(overlay.locator("svg"))["width"] > 0
    handle.update(np.full((24, 32, 3), 127, dtype=np.uint8), loading=False)
    expect(overlay).to_have_count(0)
    expect(pane).not_to_have_attribute("aria-busy", "true")
    expect(image).to_have_attribute("data-identity", "kept")
    assert box(pane) == before


@pytest.mark.matplotlib
def test_matplotlib_pane_renders_svg_and_rescales_without_a_redraw(leika_server, leika_page):
    """The figure arrives as an SVG blob, so the browser rescales it without
    Python sending a new figure. It always fits, whatever the viewer's Content
    fit, so its axes keep their shape."""
    plt = pytest.importorskip("matplotlib.pyplot")
    figure, axes = plt.subplots()
    axes.plot([0, 1, 2], [1, 3, 2])
    axes.set_title("First figure")
    try:
        handle = leika_server.panes.add_matplotlib(figure, pane_id="figure", title="Figure")
        pane = leika_page.locator('[data-viewport-pane="figure"]')
        image = leika_page.locator('[data-viewport-pane-content="figure"] img')
        expect(leika_page.locator('[data-viewport-pane-title="figure"]')).to_have_text("Figure")
        expect(image).to_have_count(1)
        leika_page.evaluate(
            "localStorage.setItem('leika.settings.v4', JSON.stringify({contentFit: 'stretch'}))"
        )
        leika_page.reload()
        photo = leika_server.panes.add_image(np.zeros((12, 16, 3), np.uint8), pane_id="photo")
        expect(leika_page.locator('[data-viewport-pane="photo"] img')).to_have_css(
            "object-fit", "fill"
        )
        expect(image).to_have_css("object-fit", "contain")
        photo.remove()
        source = image.get_attribute("src")
        assert source is not None and source.startswith("blob:")
        assert image.evaluate("async (el) => (await (await fetch(el.src)).blob()).type") == (
            "image/svg+xml"
        )

        before = box(image)["width"]
        leika_page.set_viewport_size({"width": 700, "height": 600})
        # The pane follows the viewport through a ResizeObserver, a frame or more later.
        leika_page.wait_for_function(
            """(width) => document.querySelector('[data-viewport-pane-content="figure"] img')
                .getBoundingClientRect().width !== width""",
            arg=before,
        )
        assert image.get_attribute("src") == source

        image.evaluate("element => { element.dataset.identity = 'kept'; }")
        axes.set_title("Second figure")
        handle.update(figure)
        expect(image).not_to_have_attribute("src", source)
        expect(image).to_have_attribute("data-identity", "kept")
        expect(image).to_have_count(1)
        handle.remove()
        expect(pane).to_have_count(0)
    finally:
        plt.close(figure)
