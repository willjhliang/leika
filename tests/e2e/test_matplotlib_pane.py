from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .utils import box


@pytest.mark.matplotlib
def test_matplotlib_pane_renders_svg_and_rescales_without_a_redraw(leika_server, leika_page):
    """The figure arrives as an SVG blob, so the browser rescales it without
    Python sending a new figure."""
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

        image.evaluate("element => { element.dataset.leikaImageIdentity = 'kept'; }")
        axes.set_title("Second figure")
        handle.update(figure)
        expect(image).not_to_have_attribute("src", source)
        expect(image).to_have_attribute("data-leika-image-identity", "kept")
        expect(image).to_have_count(1)
        handle.remove()
        expect(pane).to_have_count(0)
    finally:
        plt.close(figure)
