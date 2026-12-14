from __future__ import annotations

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

import leika

from .utils import (
    MARK,
    box,
    find_gui_input,
    find_gui_row,
    mark_look,
    mark_name,
    open_leika,
    wait_until,
)


def selector(page: Page) -> Locator:
    return page.locator("[data-leika-page-menu]")


def choose_page(page: Page, name: str) -> None:
    selector(page).click()
    page.get_by_role("option", name=name, exact=True).click()
    expect(selector(page)).to_have_attribute("aria-label", f"Page: {name}")


def test_the_page_menu_switches_scoped_panes_and_restores_the_active_page(leika_server, page):
    """With nowhere to switch, the panel header names the one page; with more,
    that name is a pill opening a menu of every page. Pages may reuse pane IDs
    without sharing content, and the browser remembers which one it showed."""
    leika_server.panes.add_image(np.zeros((8, 8, 3), np.uint8), pane_id="shared", title="Main pane")
    leika_server.gui.add_checkbox("Main control", initial_value=True)
    open_leika(page, leika_server.url)
    expect(selector(page)).to_have_count(0)
    title = page.get_by_test_id("control-panel").locator("[data-leika-page-title]")
    expect(title).to_be_visible()
    expect(title).to_have_text("Main")
    # The name's 8px padding starts 4px from the mark's round button.
    mark = box(page.locator(f"[data-leika-panel-header] > {MARK}"))
    mark_right = mark["x"] + mark["width"]
    assert box(title)["x"] == pytest.approx(mark_right + 4, abs=0.5)
    # In a label's weight, as folder titles are.
    label = page.locator('[data-slot="field-label"]', has_text="Main control")
    expect(title).to_have_css("font-weight", label.evaluate("e => getComputedStyle(e).fontWeight"))

    analysis = leika_server.pages.add("Analysis", page_id="analysis")
    leika_server.pages.add("Rollouts", page_id="rollouts")
    white = np.full((8, 8, 3), 255, np.uint8)
    analysis.panes.add_image(white, pane_id="shared", title="Analysis pane")
    analysis.gui.add_checkbox("Analysis control", initial_value=True)
    shared_title = page.locator('[data-viewport-pane-title="shared"]')

    # The pill takes the title's place after Leika's mark at the start of the
    # header row, its name where the title's was, level with the settings
    # button; the panes keep the canvas to its top.
    trigger = selector(page)
    expect(trigger).to_have_attribute("aria-label", "Page: Main")
    expect(page.locator("[data-leika-page-title]")).to_have_count(0)
    header = box(page.locator("[data-leika-panel-header]"))
    pill = box(trigger)
    settings = box(page.get_by_role("button", name="Settings", exact=True))
    assert mark["x"] == pytest.approx(header["x"], abs=0.5)
    assert pill["x"] == pytest.approx(mark_right + 4, abs=0.5)
    assert pill["y"] + pill["height"] / 2 == pytest.approx(
        settings["y"] + settings["height"] / 2, abs=0.5
    )
    assert pill["height"] == pytest.approx(settings["height"], abs=0.5)
    assert box(page.locator("[data-viewport-workspace]"))["y"] == 0.0
    expect(shared_title).to_have_text("Main pane")

    # The menu opens below the pill, whichever page is chosen, and lists the
    # pages in the server's order.
    trigger.click()
    menu = page.locator('[data-slot="select-content"]')
    expect(menu).to_have_attribute("data-side", "bottom")
    expect(menu).to_have_attribute("data-align-trigger", "false")
    expect(page.get_by_role("option")).to_have_text(["Main", "Analysis", "Rollouts"])
    page.get_by_role("option", name="Analysis", exact=True).click()
    expect(trigger).to_have_attribute("aria-label", "Page: Analysis")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(page.locator('[data-viewport-pane="shared"]')).to_have_count(1)
    expect(shared_title).to_have_text("Analysis pane")

    # The choice returns after the replay, though the default page is declared first.
    page.reload()
    expect(trigger).to_have_attribute("aria-label", "Page: Analysis", timeout=10_000)
    expect(shared_title).to_have_text("Analysis pane")

    analysis.name = "Results"
    expect(trigger).to_have_attribute("aria-label", "Page: Results")

    # The keyboard opens the menu on the current page, moves through it, and
    # chooses a page. The list takes focus a moment after it opens, which
    # WebKit can take longer to reach; until then the trigger takes the keys.
    trigger.focus()
    page.keyboard.press("ArrowDown")
    current = page.get_by_role("option", name="Results", exact=True)
    expect(current).to_have_attribute("data-highlighted", "")
    expect(current).to_be_focused()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    expect(trigger).to_have_attribute("aria-label", "Page: Main")
    expect(shared_title).to_have_text("Main pane")

    # The phone's sheet keeps the pill in its header, and choosing a page
    # there leaves a folded sheet folded.
    page.set_viewport_size({"width": 420, "height": 700})
    sheet = page.locator("[data-leika-bottom-panel]")
    expect(sheet.locator("[data-leika-page-menu]")).to_have_count(1)
    sheet.locator("[data-leika-bottom-panel-handle]").click()
    expect(sheet.locator("[data-leika-panel-body]")).to_be_hidden()
    choose_page(page, "Results")
    expect(shared_title).to_have_text("Analysis pane")
    expect(sheet.locator("[data-leika-panel-body]")).to_be_hidden()


def palette_commands(page: Page) -> list[str]:
    """Open the command palette, read the labels it offers, and close it."""
    page.get_by_test_id("control-panel").locator("[data-leika-command-palette-trigger]").click()
    palette = page.locator("[data-leika-command-palette]")
    expect(palette.locator("[data-leika-command-action]").first).to_be_visible()
    labels = palette.locator("[data-leika-command-action]").all_inner_texts()
    page.keyboard.press("Escape")
    expect(palette).to_have_count(0)
    # Each row reads its label, then its hotkey.
    return [label.splitlines()[0].strip() for label in labels]


def press_unfocused(page: Page, *keys: str) -> None:
    page.evaluate("() => document.activeElement?.blur()")
    for key in keys:
        page.keyboard.press(key)


def test_each_page_has_its_own_controls_and_commands(leika_server, page):
    """Choosing a page switches the panel's controls and the commands its
    palette and hotkeys offer. Controls keep their values and folders across switches,
    and a page without controls has a bare header."""
    analysis = leika_server.pages.add("Analysis", page_id="analysis")
    leika_server.pages.add("Notes", page_id="notes")
    triggered: list[str] = []
    leika_server.gui.add_text("Main note", initial_value="")
    leika_server.gui.add_command("Save run", lambda: triggered.append("save"), hotkey="S")
    with analysis.gui.add_folder("Fit"):
        rate = analysis.gui.add_text("Optimizer", initial_value="adam")
        analysis.gui.add_slider("Momentum", min=0.0, max=1.0, step=0.1, initial_value=0.9)
    analysis.gui.add_command("Refit", lambda: triggered.append("refit"), hotkey="R")
    updates: list[str] = []
    rate.on_update(lambda event: updates.append(event.value))

    open_leika(page, leika_server.url)
    panel = page.get_by_test_id("control-panel")
    fit = panel.get_by_text("Fit", exact=True)
    main_note = find_gui_input(page, "Main note")
    expect(main_note).to_be_visible()
    expect(find_gui_row(page, "Optimizer")).to_be_hidden()
    main_note.fill("typed here")
    assert palette_commands(page) == ["Save run"]

    choose_page(page, "Analysis")
    optimizer = find_gui_input(page, "Optimizer")
    expect(optimizer).to_be_visible()
    expect(fit).to_be_visible()
    expect(find_gui_row(page, "Main note")).to_be_hidden()
    # Laid out while its page was hidden, the slider still places its thumb.
    expect(find_gui_row(page, "Momentum").locator('[data-slot="slider-thumb"]')).to_be_visible()
    optimizer.fill("sgd")
    wait_until(lambda: rate.value == "sgd" and updates[-1:] == ["sgd"])
    assert palette_commands(page) == ["Refit"]
    press_unfocused(page, "s", "r")
    wait_until(lambda: triggered == ["refit"])
    fit.click()
    expect(optimizer).to_be_hidden()

    choose_page(page, "Notes")
    expect(panel.locator("[data-leika-panel-body]")).to_be_hidden()
    expect(panel.locator("[data-leika-command-palette-trigger]")).to_have_count(0)
    press_unfocused(page, "r", "Control+K")
    expect(page.locator("[data-leika-command-palette]")).to_have_count(0)

    choose_page(page, "Main")
    expect(main_note).to_have_value("typed here")
    press_unfocused(page, "s")
    wait_until(lambda: triggered == ["refit", "save"])

    # The folder folded on Analysis stays folded.
    choose_page(page, "Analysis")
    expect(fit).to_be_visible()
    expect(optimizer).to_be_hidden()
    fit.click()
    expect(optimizer).to_have_value("sgd")


def test_a_long_page_name_ellipsizes_and_a_long_page_list_scrolls(leika_server, page):
    """A long page name ends in an ellipsis without crowding Leika's mark or the
    settings button out of the header, and a list longer than the window
    scrolls inside its menu."""
    long_name = " ".join(["A rather long page name that will not fit"] * 3)
    leika_server.pages.add(long_name, page_id="long")
    for index in range(30):
        leika_server.pages.add(f"Page {index + 1}", page_id=f"page-{index + 1}")
    open_leika(page, leika_server.url)

    choose_page(page, long_name)
    text = selector(page).locator("[data-leika-hover-scroll-content]")
    expect(text).to_have_css("text-overflow", "ellipsis")
    assert text.evaluate("element => element.scrollWidth > element.clientWidth")
    header = box(page.locator("[data-leika-panel-header]"))
    pill = box(selector(page))
    mark = page.locator(MARK)
    expect(mark).to_be_visible()
    assert box(mark)["x"] >= header["x"] - 0.5
    assert box(mark)["x"] + box(mark)["width"] <= pill["x"]
    settings = page.get_by_role("button", name="Settings", exact=True)
    expect(settings).to_be_visible()
    settings_box = box(settings)
    assert settings_box["x"] >= pill["x"] + pill["width"]
    assert settings_box["x"] + settings_box["width"] <= header["x"] + header["width"] + 0.5
    assert settings_box["y"] < pill["y"] + pill["height"]

    selector(page).click()
    menu = page.locator('[data-slot="select-content"]')
    # Measured once its entrance has ended.
    expect(menu).to_be_visible()
    menu.evaluate("e => Promise.all(e.getAnimations().map((a) => a.finished))")
    menu_box = box(menu)
    assert menu_box["y"] + menu_box["height"] <= page.viewport_size["height"]
    assert menu.evaluate("element => element.scrollHeight > element.clientHeight")
    last = page.get_by_role("option", name="Page 30", exact=True)
    last.scroll_into_view_if_needed()
    last.click()
    expect(selector(page)).to_have_attribute("aria-label", "Page: Page 30")


def test_a_typical_page_name_fits_beside_every_header_control(leika_server, page):
    """At the panel's default width, with Leika's mark, the command palette
    and the settings beside it, the page menu shows a typical page name whole,
    on the desktop panel and on the phone's sheet."""
    names = ("Episode", "Analysis", "Rollouts")
    for name in names:
        added = leika_server.pages.add(name, page_id=name.lower())
        added.gui.add_command("Refit", lambda: None)
        added.gui.add_checkbox("Animate", initial_value=True)
    open_leika(page, leika_server.url)
    text = selector(page).locator("[data-leika-hover-scroll-content]")
    for width in (1280, 420):
        page.set_viewport_size({"width": width, "height": 800})
        for name in names:
            choose_page(page, name)
            expect(page.get_by_role("button", name="Command palette", exact=True)).to_be_visible()
            expect(text).to_have_text(name)
            assert text.evaluate("e => e.scrollWidth <= e.clientWidth"), (width, name)


def center_pixel(page: Page, pane_id: str) -> tuple[int, ...]:
    """One decoded image pixel, without depending on screenshots."""
    return tuple(
        page.locator(f'[data-viewport-pane-content="{pane_id}"] img').evaluate(
            """async (image) => {
                await image.decode();
                const canvas = document.createElement("canvas");
                canvas.width = image.naturalWidth;
                canvas.height = image.naturalHeight;
                const context = canvas.getContext("2d", {willReadFrequently: true});
                context.drawImage(image, 0, 0);
                const x = Math.floor(canvas.width / 2), y = Math.floor(canvas.height / 2);
                return Array.from(context.getImageData(x, y, 1, 1).data);
            }"""
        )
    )


def watch_pane_hosts(page: Page) -> None:
    """Record the workspace's pane count at every mutation from now on."""
    page.evaluate(
        """() => {
            const workspace = document.querySelector("[data-viewport-workspace]");
            const count = () => workspace.querySelectorAll("[data-viewport-pane]").length;
            window.__leikaPaneHostCounts = [count()];
            window.__leikaPaneHostObserver ??= new MutationObserver(
                () => window.__leikaPaneHostCounts.push(count()),
            );
            window.__leikaPaneHostObserver.observe(workspace, {childList: true, subtree: true});
        }"""
    )


def assert_workspace_never_emptied(page: Page) -> None:
    counts = page.evaluate("() => window.__leikaPaneHostCounts")
    assert counts and min(counts) > 0, counts


def assert_page_refreshing(page: Page, refreshing: bool) -> None:
    mark = page.locator(MARK)
    live_status = page.locator('span[role="status"][aria-live="polite"][aria-atomic="true"]')
    workspace = page.locator("[data-viewport-workspace]")
    canvas = page.locator("[data-viewport-grid-canvas]")
    expect(live_status).to_have_count(1)
    status = "Loading page" if refreshing else "Connected"
    expect(mark).to_have_attribute("aria-label", mark_name(status))
    expect(live_status).to_have_text("Loading page" if refreshing else "")
    expect(workspace).to_have_attribute("aria-busy", "true" if refreshing else "false")
    # The tests' reduced motion pulses the mark rather than turning it.
    wait_until(lambda: mark_look(mark) == ("pulsing" if refreshing else "normal"), timeout=5.0)
    if refreshing:
        expect(canvas).to_have_attribute("inert", "")
    else:
        expect(canvas).not_to_have_attribute("inert", "")


def test_page_switch_keeps_pixels_visible_and_revalidates_a_cached_page(leika_server, page):
    """While a switch waits on the server's replay, the workspace keeps
    painting: the outgoing page for a page never loaded, the cached copy for
    one that was, which the replay then brings up to date."""
    old_main_pixel = (16, 32, 48, 255)
    latest_main_pixel = (224, 112, 40, 255)
    analysis_pixel = (80, 144, 208, 255)
    main = leika_server.panes.add_image(
        np.full((16, 16, 4), old_main_pixel, dtype=np.uint8),
        pane_id="main-image",
        title="Main image",
        format="png",
    )
    analysis = leika_server.pages.add("Analysis", page_id="analysis")
    analysis.panes.add_image(
        np.full((16, 16, 4), analysis_pixel, dtype=np.uint8),
        pane_id="analysis-image",
        title="Analysis image",
        format="png",
    )
    open_leika(page, leika_server.url)
    main_title = page.locator('[data-viewport-pane-title="main-image"]')
    mark = page.locator(MARK)
    expect(main_title).to_have_text("Main image")
    assert center_pixel(page, "main-image") == old_main_pixel
    settled_mark = box(mark)

    def switch_with_replay_paused(name: str) -> None:
        watch_pane_hosts(page)
        with leika_server.atomic():
            choose_page(page, name)
            page.wait_for_timeout(50)
            expect(main_title).to_have_text("Main image")
            assert center_pixel(page, "main-image") == old_main_pixel
            assert_workspace_never_emptied(page)
            assert_page_refreshing(page, True)
            assert box(mark) == settled_mark

    switch_with_replay_paused("Analysis")
    expect(page.locator('[data-viewport-pane-title="analysis-image"]')).to_have_text(
        "Analysis image"
    )
    assert_page_refreshing(page, False)
    assert center_pixel(page, "analysis-image") == analysis_pixel
    assert_workspace_never_emptied(page)

    # Main changes while it is not shown.
    main.update(np.full((16, 16, 4), latest_main_pixel, dtype=np.uint8))
    main.title = "Updated main image"
    switch_with_replay_paused("Main")
    expect(main_title).to_have_text("Updated main image")
    assert_page_refreshing(page, False)
    wait_until(lambda: center_pixel(page, "main-image") == latest_main_pixel, timeout=5.0)
    assert_workspace_never_emptied(page)


def test_plotly_loads_once_when_a_plot_first_shows_and_survives_a_reconnect(leika_server, page):
    """Plotly's script loads only when a page shows a plot: once for every plot,
    and not again after a reconnect to a restarted server."""
    go = pytest.importorskip("plotly.graph_objects")
    mark = page.locator(MARK)
    scripts: list[str] = []
    page.on(
        "request",
        lambda request: scripts.append(request.url) if "/leika-assets/" in request.url else None,
    )

    def declare(server: leika.Server) -> None:
        plots = server.pages.add("Plots", page_id="plots")
        plots.panes.add_plotly(go.Figure(go.Scatter(y=[3, 4])), pane_id="plot")
        plots.panes.add_plotly(go.Figure(go.Bar(y=[1, 2])), pane_id="bars")

    declare(leika_server)
    open_leika(page, leika_server.url)
    page.wait_for_timeout(300)
    assert scripts == []
    assert page.evaluate("() => window.Plotly === undefined")

    choose_page(page, "Plots")
    expect(page.locator(".js-plotly-plot")).to_have_count(2, timeout=15_000)
    assert len(scripts) == 1
    choose_page(page, "Main")
    leika_server.stop()
    expect(mark).to_have_attribute("aria-label", mark_name("Connecting…"), timeout=15_000)

    # The same workspace keeps its panes, and names the runtime once more.
    with leika.Server(
        host="127.0.0.1",
        port=leika_server.port,
        workspace_id=leika_server.workspace_id,
        verbose=False,
    ) as restarted:
        declare(restarted)
        expect(mark).to_have_attribute("aria-label", mark_name("Connected"), timeout=15_000)
        choose_page(page, "Plots")
        expect(page.locator(".js-plotly-plot")).to_have_count(2, timeout=15_000)
    assert len(scripts) == 1
