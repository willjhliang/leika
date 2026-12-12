from __future__ import annotations

from playwright.sync_api import expect

from .utils import find_gui_input, open_leika, wait_until


def test_values_and_modal_dismissal_synchronize_and_disconnects_are_removed(
    leika_server, gui, page, page_errors
):
    slider = gui.add_slider("Shared gain", min=0.0, max=10.0, step=0.1, initial_value=1.0)
    # A modal on `server.gui` is global, so its dismissal is too.
    modal = gui.add_modal("Details")
    with modal:
        gui.add_text(None, "Shared across clients.", editable=False, markdown=True)
    second = page.context.new_page()
    second.on("pageerror", lambda error: page_errors.append(str(error)))
    dialogs = [each.locator('[data-slot="dialog-content"]') for each in (page, second)]
    for each, each_dialog in zip((page, second), dialogs):
        open_leika(each, leika_server.url)
        expect(each_dialog).to_be_visible()
    wait_until(lambda: len(leika_server.clients) == 2, timeout=3.0)
    page.locator('[data-slot="dialog-close"]').click()
    for each_dialog in dialogs:
        expect(each_dialog).to_have_count(0)
    wait_until(lambda: modal._impl.removed, timeout=5.0)

    source = find_gui_input(page, "Shared gain")
    source.fill("7.5")
    source.press("Enter")
    expect(find_gui_input(second, "Shared gain")).to_have_value("7.5")
    wait_until(lambda: slider.value == 7.5)

    second.close()
    wait_until(lambda: len(leika_server.clients) == 1, timeout=3.0)
