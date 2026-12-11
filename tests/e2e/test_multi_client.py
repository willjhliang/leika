from __future__ import annotations

from playwright.sync_api import expect

from .utils import find_gui_input, open_leika, wait_until


def test_values_synchronize_and_disconnects_are_removed(leika_server, page, page_errors):
    slider = leika_server.gui.add_slider(
        "Shared gain", min=0.0, max=10.0, step=0.1, initial_value=1.0
    )
    second = page.context.new_page()
    second.on("pageerror", lambda error: page_errors.append(str(error)))
    for each in (page, second):
        open_leika(each, leika_server.url)
    wait_until(lambda: len(leika_server.clients) == 2, timeout=3.0)

    source = find_gui_input(page, "Shared gain")
    source.fill("7.5")
    source.press("Enter")
    expect(find_gui_input(second, "Shared gain")).to_have_value("7.5")
    wait_until(lambda: slider.value == 7.5)

    second.close()
    wait_until(lambda: len(leika_server.clients) == 1, timeout=3.0)
