from __future__ import annotations

import numpy as np
from playwright.sync_api import expect

from .utils import box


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
    expect(overlay).to_have_attribute("aria-label", "Loading")
    expect(image).to_have_count(1)
    before = box(pane)
    image.evaluate("element => { element.dataset.mountIdentity = 'kept'; }")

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
    handle.update(np.full((24, 32, 3), 127, dtype=np.uint8), loading=False)
    expect(overlay).to_have_count(0)
    expect(pane).not_to_have_attribute("aria-busy", "true")
    expect(image).to_have_attribute("data-mount-identity", "kept")
    assert box(pane) == before
