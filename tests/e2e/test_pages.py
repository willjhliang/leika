from __future__ import annotations

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

import leika

from .utils import box, find_gui_input, find_gui_row, open_leika, wait_until


def tab(page: Page, name: str) -> Locator:
    return page.get_by_role("tablist", name="Pages").get_by_role("tab", name=name, exact=True)


def test_a_single_page_has_no_tab_bar(leika_server, page):
    """With nowhere to switch there is no bar, and the panel header names the
    one page instead."""
    open_leika(page, leika_server.url)
    expect(page.locator("[data-leika-page-tabs]")).to_have_count(0)
    expect(page.get_by_role("tablist", name="Pages")).to_have_count(0)
    assert box(page.locator("[data-viewport-workspace]"))["y"] == 0.0
    title = page.get_by_test_id("control-panel").locator("[data-leika-page-title]")
    expect(title).to_be_visible()
    expect(title).to_have_text("Main")


def test_page_tabs_switch_scoped_panes_and_restore_the_active_page(leika_server, page):
    """Pages may reuse pane IDs without sharing content, and the browser
    remembers which one it showed."""
    analysis = leika_server.pages.add("Analysis", page_id="analysis")
    leika_server.pages.add("Rollouts", page_id="rollouts")
    leika_server.panes.add_image(
        np.zeros((8, 8, 3), dtype=np.uint8), pane_id="shared", title="Main pane"
    )
    analysis.panes.add_image(
        np.full((8, 8, 3), 255, dtype=np.uint8), pane_id="shared", title="Analysis pane"
    )
    open_leika(page, leika_server.url)
    shared_title = page.locator('[data-viewport-pane-title="shared"]')

    # One tab per page in the server's order, across the top of the canvas
    # beside the docked panel.
    bar = page.get_by_role("tablist", name="Pages")
    expect(bar.get_by_role("tab")).to_have_text(["Main", "Analysis", "Rollouts"])
    expect(tab(page, "Main")).to_have_attribute("aria-selected", "true")
    expect(tab(page, "Analysis")).to_have_attribute("aria-selected", "false")
    bar_box = box(bar)
    assert bar_box["y"] == 0.0
    assert box(page.locator("[data-viewport-workspace]"))["y"] == pytest.approx(
        bar_box["height"], abs=0.5
    )
    panel = box(page.get_by_test_id("control-panel"))
    assert bar_box["x"] == pytest.approx(panel["x"] + panel["width"], abs=0.5)
    # The tabs name every page, so the header does not.
    expect(page.locator("[data-leika-page-title]")).to_have_count(0)
    expect(shared_title).to_have_text("Main pane")

    tab(page, "Analysis").click()
    expect(tab(page, "Analysis")).to_have_attribute("aria-selected", "true")
    expect(tab(page, "Main")).to_have_attribute("aria-selected", "false")
    expect(page.locator('[data-viewport-pane="shared"]')).to_have_count(1)
    expect(shared_title).to_have_text("Analysis pane")

    # The choice returns after the replay, though the default page is declared first.
    page.reload()
    expect(tab(page, "Analysis")).to_have_attribute("aria-selected", "true", timeout=10_000)
    expect(shared_title).to_have_text("Analysis pane")

    # Arrow keys move focus without opening each tab they pass; Enter opens one.
    tab(page, "Analysis").focus()
    page.keyboard.press("ArrowLeft")
    expect(tab(page, "Main")).to_be_focused()
    expect(tab(page, "Analysis")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Enter")
    expect(tab(page, "Main")).to_have_attribute("aria-selected", "true")
    expect(shared_title).to_have_text("Main pane")

    analysis.name = "Results"
    expect(tab(page, "Results")).to_be_visible()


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
    """A tab switches the panel's controls and the commands its palette and
    hotkeys offer. Controls keep their values and folders across switches,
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

    tab(page, "Analysis").click()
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

    tab(page, "Notes").click()
    expect(tab(page, "Notes")).to_have_attribute("aria-selected", "true")
    expect(panel.locator("[data-leika-panel-body]")).to_be_hidden()
    expect(panel.locator("[data-leika-command-palette-trigger]")).to_have_count(0)
    press_unfocused(page, "r", "Control+K")
    expect(page.locator("[data-leika-command-palette]")).to_have_count(0)

    tab(page, "Main").click()
    expect(main_note).to_have_value("typed here")
    press_unfocused(page, "s")
    wait_until(lambda: triggered == ["refit", "save"])

    # The folder folded on Analysis stays folded.
    tab(page, "Analysis").click()
    expect(fit).to_be_visible()
    expect(optimizer).to_be_hidden()
    fit.click()
    expect(optimizer).to_have_value("sgd")


def test_many_page_tabs_scroll_sideways_and_ellipsize(leika_server, page):
    """Tabs keep to one row: past the canvas's width the bar scrolls without a
    scrollbar, and a long name ends in an ellipsis."""
    leika_server.pages.add("A rather long page name that will not fit " * 3, page_id="long")
    for index in range(12):
        leika_server.pages.add(f"Page {index + 1}", page_id=f"page-{index + 1}")
    open_leika(page, leika_server.url)

    bar = page.locator("[data-leika-page-tabs]")
    metrics = bar.evaluate(
        """bar => ({
            clientWidth: bar.clientWidth,
            clientHeight: bar.clientHeight,
            scrollWidth: bar.scrollWidth,
            offsetHeight: bar.offsetHeight,
            rows: new Set([...bar.querySelectorAll('[role="tab"]')]
                .map(tab => Math.round(tab.getBoundingClientRect().top))).size,
        })"""
    )
    assert metrics["rows"] == 1, metrics
    assert metrics["scrollWidth"] > metrics["clientWidth"], metrics
    assert metrics["clientHeight"] == metrics["offsetHeight"], metrics
    long_tab = bar.locator('[data-leika-page-tab="long"] [data-leika-hover-scroll-content]')
    expect(long_tab).to_have_css("text-overflow", "ellipsis")
    assert long_tab.evaluate("element => element.scrollWidth > element.clientWidth")

    # The last page is reachable from the keyboard and scrolls into view.
    tab(page, "Main").focus()
    page.keyboard.press("End")
    last = tab(page, "Page 12")
    expect(last).to_be_focused()
    page.keyboard.press("Enter")
    expect(last).to_have_attribute("aria-selected", "true")
    expect(last).to_be_in_viewport()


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
    connection = page.locator("[data-leika-connection-trigger]")
    label = connection.locator("[data-leika-connection-label]")
    spinner = connection.locator('[data-slot="spinner"]')
    live_status = page.locator('span[role="status"][aria-live="polite"][aria-atomic="true"]')
    workspace = page.locator("[data-viewport-workspace]")
    canvas = page.locator("[data-viewport-grid-canvas]")
    padding = connection.evaluate(
        "e => [getComputedStyle(e).paddingLeft, getComputedStyle(e).paddingRight]"
    )
    assert padding == ["4px", "8px"]
    expect(page.locator("[data-viewport-page-refreshing]")).to_have_count(0)
    expect(live_status).to_have_count(1)
    if refreshing:
        expect(connection).to_have_attribute("data-leika-page-refreshing", "true")
        expect(connection).to_have_attribute("aria-label", "Loading page; connection details")
        expect(label).to_have_text("Loading")
        expect(spinner).to_have_count(1)
        assert spinner.evaluate("e => getComputedStyle(e).color") == label.evaluate(
            "e => getComputedStyle(e).color"
        )
        expect(live_status).to_have_text("Loading page")
        expect(workspace).to_have_attribute("aria-busy", "true")
        expect(canvas).to_have_attribute("inert", "")
    else:
        expect(connection).not_to_have_attribute("data-leika-page-refreshing", "true")
        expect(connection).to_have_attribute("aria-label", "Connected; connection details")
        expect(label).to_have_text("Connected")
        expect(spinner).to_have_count(0)
        expect(live_status).to_have_text("")
        expect(workspace).to_have_attribute("aria-busy", "false")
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
    badge = page.locator("[data-leika-connection-trigger]")
    expect(main_title).to_have_text("Main image")
    assert center_pixel(page, "main-image") == old_main_pixel
    settled_badge_width = box(badge)["width"]

    def switch_with_replay_paused(name: str) -> None:
        watch_pane_hosts(page)
        with leika_server.atomic():
            tab(page, name).click()
            page.wait_for_timeout(50)
            expect(tab(page, name)).to_have_attribute("aria-selected", "true")
            expect(main_title).to_have_text("Main image")
            assert center_pixel(page, "main-image") == old_main_pixel
            assert_workspace_never_emptied(page)
            assert_page_refreshing(page, True)
            assert box(badge)["width"] < settled_badge_width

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


def test_a_browser_that_loaded_plotly_reconnects_on_another_page(leika_server, page):
    go = pytest.importorskip("plotly.graph_objects")
    label = page.locator("[data-leika-connection-label]")

    def declare(server: leika.Server) -> None:
        plots = server.pages.add("Plots", page_id="plots")
        plots.panes.add_plotly(go.Figure(go.Scatter(y=[3, 4])), pane_id="plot")

    declare(leika_server)
    open_leika(page, leika_server.url)
    page.wait_for_function("() => window.Plotly !== undefined", timeout=15_000)
    leika_server.stop()
    expect(label).to_have_text("Connecting...", timeout=15_000)

    # The same workspace keeps its panes, and replays the runtime once more.
    with leika.Server(
        host="127.0.0.1",
        port=leika_server.port,
        workspace_id=leika_server.workspace_id,
        verbose=False,
    ) as restarted:
        declare(restarted)
        expect(label).to_have_text("Connected", timeout=15_000)
