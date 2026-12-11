from __future__ import annotations

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

import leika

from .utils import find_gui_input, find_gui_row, wait_until


def _open(page: Page, server: leika.Server) -> None:
    page.goto(server.url)
    page.wait_for_selector('[data-viewport-workspace][aria-busy="false"]', timeout=15_000)


def _tab(page: Page, name: str) -> Locator:
    return page.get_by_role("tablist", name="Pages").get_by_role("tab", name=name, exact=True)


def _top(locator: Locator) -> float:
    bounds = locator.bounding_box()
    assert bounds is not None
    return bounds["y"]


def test_a_single_page_has_no_tab_bar(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """A workspace with nowhere to switch has no bar and leaves no room for one:
    the panel header names its one page instead."""

    _open(page, leika_server)

    expect(page.locator("[data-leika-page-tabs]")).to_have_count(0)
    expect(page.get_by_role("tablist", name="Pages")).to_have_count(0)
    assert _top(page.locator("[data-viewport-workspace]")) == 0.0

    title = page.get_by_test_id("control-panel").locator("[data-leika-page-title]")
    expect(title).to_be_visible(timeout=5_000)
    expect(title).to_have_text("Main")
    assert page_errors == []


def test_page_tabs_switch_scoped_panes_and_restore_the_active_page(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """Pages may reuse pane IDs without sharing content or browser choice."""

    analysis = leika_server.pages.add("Analysis", page_id="analysis")
    leika_server.pages.add("Rollouts", page_id="rollouts")
    leika_server.panes.add_image(
        np.zeros((8, 8, 3), dtype=np.uint8),
        pane_id="shared",
        title="Main pane",
    )
    analysis.panes.add_image(
        np.full((8, 8, 3), 255, dtype=np.uint8),
        pane_id="shared",
        title="Analysis pane",
    )

    _open(page, leika_server)

    # One tab per page in the server's order, across the top of the canvas.
    bar = page.get_by_role("tablist", name="Pages")
    expect(bar).to_be_visible(timeout=5_000)
    expect(bar.get_by_role("tab")).to_have_text(["Main", "Analysis", "Rollouts"])
    expect(_tab(page, "Main")).to_have_attribute("aria-selected", "true")
    expect(_tab(page, "Analysis")).to_have_attribute("aria-selected", "false")
    workspace = page.locator("[data-viewport-workspace]")
    bar_bounds = bar.bounding_box()
    assert bar_bounds is not None
    assert bar_bounds["y"] == 0.0
    assert _top(workspace) == pytest.approx(bar_bounds["height"], abs=0.5)
    # The bar spans the canvas beside the docked panel, not the window.
    panel = page.get_by_test_id("control-panel").bounding_box()
    assert panel is not None
    assert bar_bounds["x"] == pytest.approx(panel["x"] + panel["width"], abs=0.5)
    # The tabs name every page, so the header does not name one too.
    expect(page.locator("[data-leika-page-title]")).to_have_count(0)
    expect(page.locator('[data-viewport-pane-title="shared"]')).to_have_text("Main pane")

    _tab(page, "Analysis").click()
    expect(_tab(page, "Analysis")).to_have_attribute("aria-selected", "true")
    expect(_tab(page, "Main")).to_have_attribute("aria-selected", "false")
    expect(page.locator('[data-viewport-pane="shared"]')).to_have_count(1)
    expect(page.locator('[data-viewport-pane-title="shared"]')).to_have_text("Analysis pane")

    # Page choice is browser-owned alongside layouts and returns after the
    # connection replay, even though the default page is declared first.
    page.reload()
    page.wait_for_selector("[data-viewport-workspace]", timeout=15_000)
    expect(_tab(page, "Analysis")).to_have_attribute("aria-selected", "true", timeout=10_000)
    expect(page.locator('[data-viewport-pane-title="shared"]')).to_have_text("Analysis pane")

    # Arrow keys move between tabs without replaying a page for each one they
    # pass; Enter opens the one they land on.
    _tab(page, "Analysis").focus()
    page.keyboard.press("ArrowLeft")
    expect(_tab(page, "Main")).to_be_focused()
    expect(_tab(page, "Analysis")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Enter")
    expect(_tab(page, "Main")).to_have_attribute("aria-selected", "true")
    expect(page.locator('[data-viewport-pane-title="shared"]')).to_have_text("Main pane")

    # A renamed page renames its tab.
    analysis.name = "Results"
    expect(_tab(page, "Results")).to_be_visible(timeout=5_000)
    assert page_errors == []


def _blur(page: Page) -> None:
    page.evaluate("() => document.activeElement?.blur()")


def _palette_commands(page: Page) -> list[str]:
    """Open the command palette, read the labels it offers, and close it again."""
    page.get_by_test_id("control-panel").locator("[data-leika-command-palette-trigger]").click()
    palette = page.locator("[data-leika-command-palette]")
    expect(palette).to_be_visible(timeout=5_000)
    labels = palette.locator("[data-leika-command-action]").all_inner_texts()
    page.keyboard.press("Escape")
    expect(palette).to_have_count(0)
    # Each row reads its label, then its hotkey.
    return [label.splitlines()[0].strip() for label in labels]


def test_each_page_has_its_own_controls_and_commands(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """The control panel belongs to the selected page: a tab switches its
    controls and the commands its palette and hotkeys offer. A page's
    controls keep their values and folders across switches, and a page
    without controls has a bare header, as an empty GUI does."""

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

    _open(page, leika_server)
    panel = page.get_by_test_id("control-panel")
    body = panel.locator("[data-leika-panel-body]")
    trigger = panel.locator("[data-leika-command-palette-trigger]")
    main_note = find_gui_input(page, "Main note")
    expect(main_note).to_be_visible(timeout=5_000)
    expect(find_gui_row(page, "Optimizer")).to_be_hidden()
    main_note.fill("typed here")
    assert _palette_commands(page) == ["Save run"]

    _tab(page, "Analysis").click()
    optimizer = find_gui_input(page, "Optimizer")
    expect(optimizer).to_be_visible(timeout=5_000)
    expect(panel.get_by_text("Fit", exact=True)).to_be_visible()
    expect(find_gui_row(page, "Main note")).to_be_hidden()
    # Laid out while its page was hidden, the slider still places its thumb.
    thumb = find_gui_row(page, "Momentum").locator('[data-slot="slider-thumb"]')
    expect(thumb).to_be_visible()
    # The second page's controls report to Python like the first page's.
    optimizer.fill("sgd")
    wait_until(lambda: rate.value == "sgd" and updates[-1:] == ["sgd"])
    assert _palette_commands(page) == ["Refit"]
    # Only this page's hotkeys fire.
    _blur(page)
    page.keyboard.press("s")
    page.keyboard.press("r")
    wait_until(lambda: triggered == ["refit"])
    # Folded here, the folder stays folded across a page switch.
    panel.get_by_text("Fit", exact=True).click()
    expect(optimizer).to_be_hidden()

    _tab(page, "Notes").click()
    expect(_tab(page, "Notes")).to_have_attribute("aria-selected", "true")
    expect(body).to_be_hidden()
    expect(trigger).to_have_count(0)
    _blur(page)
    page.keyboard.press("r")
    page.keyboard.press("Control+K")
    expect(page.locator("[data-leika-command-palette]")).to_have_count(0)

    _tab(page, "Main").click()
    expect(main_note).to_have_value("typed here")
    _blur(page)
    page.keyboard.press("s")
    wait_until(lambda: triggered == ["refit", "save"])

    _tab(page, "Analysis").click()
    expect(panel.get_by_text("Fit", exact=True)).to_be_visible()
    expect(optimizer).to_be_hidden()
    panel.get_by_text("Fit", exact=True).click()
    expect(optimizer).to_have_value("sgd")
    assert page_errors == []


def test_many_page_tabs_scroll_sideways_and_ellipsize(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """Tabs keep to one row: past the width of the canvas the bar scrolls,
    showing no scrollbar, and a long name ends in an ellipsis."""

    long_name = "A rather long page name that will not fit " * 3
    leika_server.pages.add(long_name, page_id="long")
    for index in range(12):
        leika_server.pages.add(f"Page {index + 1}", page_id=f"page-{index + 1}")

    _open(page, leika_server)

    bar = page.locator("[data-leika-page-tabs]")
    expect(bar).to_be_visible(timeout=5_000)
    metrics = bar.evaluate(
        """bar => ({
            height: bar.getBoundingClientRect().height,
            clientWidth: bar.clientWidth,
            clientHeight: bar.clientHeight,
            scrollWidth: bar.scrollWidth,
            offsetHeight: bar.offsetHeight,
            rows: new Set(
                [...bar.querySelectorAll('[role="tab"]')].map(
                    tab => Math.round(tab.getBoundingClientRect().top),
                ),
            ).size,
        })"""
    )
    assert metrics["rows"] == 1, metrics
    assert metrics["scrollWidth"] > metrics["clientWidth"], metrics
    # No horizontal scrollbar takes room from the row.
    assert metrics["clientHeight"] == metrics["offsetHeight"], metrics

    long_tab = bar.locator('[data-leika-page-tab="long"] [data-leika-hover-scroll-content]')
    expect(long_tab).to_have_css("text-overflow", "ellipsis")
    assert long_tab.evaluate("element => element.scrollWidth > element.clientWidth")

    # The last page is reachable from the keyboard and scrolls into view.
    _tab(page, "Main").focus()
    page.keyboard.press("End")
    last = _tab(page, "Page 12")
    expect(last).to_be_focused()
    page.keyboard.press("Enter")
    expect(last).to_have_attribute("aria-selected", "true")
    expect(last).to_be_in_viewport()
    assert page_errors == []


def _center_pixel(page: Page, pane_id: str) -> tuple[int, int, int, int]:
    """Read one rendered image pixel without depending on screenshots."""

    values = page.locator(f'[data-viewport-pane-content="{pane_id}"] img').evaluate(
        """async (image) => {
            await image.decode();
            const canvas = document.createElement("canvas");
            canvas.width = image.naturalWidth;
            canvas.height = image.naturalHeight;
            const context = canvas.getContext("2d", {willReadFrequently: true});
            context.drawImage(image, 0, 0);
            return Array.from(
                context.getImageData(
                    Math.floor(canvas.width / 2),
                    Math.floor(canvas.height / 2),
                    1,
                    1,
                ).data,
            );
        }"""
    )
    return tuple(values)


def _start_pane_host_observer(page: Page) -> None:
    page.evaluate(
        """() => {
            window.__leikaPaneHostCounts = [];
            const workspace = document.querySelector("[data-viewport-workspace]");
            const inspect = () => {
                window.__leikaPaneHostCounts.push(
                    workspace.querySelectorAll("[data-viewport-pane]").length,
                );
            };
            window.__leikaPaneHostObserver = new MutationObserver(inspect);
            window.__leikaPaneHostObserver.observe(workspace, {
                childList: true,
                subtree: true,
            });
            inspect();
        }"""
    )


def _assert_no_empty_workspace(page: Page) -> None:
    counts = page.evaluate("() => window.__leikaPaneHostCounts")
    assert counts
    assert min(counts) > 0, counts


def _connection_badge_width(page: Page) -> float:
    bounds = page.locator("[data-leika-connection-trigger]").bounding_box()
    assert bounds is not None
    return bounds["width"]


def _assert_connection_badge_padding(page: Page) -> None:
    padding = page.locator("[data-leika-connection-trigger]").evaluate(
        "element => { const style = getComputedStyle(element); "
        "return [style.paddingLeft, style.paddingRight]; }"
    )
    assert padding == ["4px", "8px"]


def _assert_page_refreshing(page: Page, refreshing: bool) -> None:
    connection = page.locator("[data-leika-connection-trigger]")
    label = connection.locator("[data-leika-connection-label]")
    spinner = connection.locator('[data-slot="spinner"]')
    live_status = page.locator('span[role="status"][aria-live="polite"][aria-atomic="true"]')
    workspace = page.locator("[data-viewport-workspace]")
    canvas = page.locator("[data-viewport-grid-canvas]")
    _assert_connection_badge_padding(page)
    expect(page.locator("[data-viewport-page-refreshing]")).to_have_count(0)
    expect(live_status).to_have_count(1)

    if refreshing:
        expect(connection).to_have_attribute("data-leika-page-refreshing", "true")
        expect(connection).to_have_attribute("aria-label", "Loading page; connection details")
        expect(label).to_have_text("Loading")
        expect(spinner).to_have_count(1)
        assert spinner.evaluate("element => getComputedStyle(element).color") == label.evaluate(
            "element => getComputedStyle(element).color"
        )
        expect(live_status).to_have_text("Loading page")
        expect(workspace).to_have_attribute("aria-busy", "true")
        expect(canvas).to_have_attribute("inert", "")
        return

    expect(connection).not_to_have_attribute("data-leika-page-refreshing", "true")
    expect(connection).to_have_attribute("aria-label", "Connected; connection details")
    expect(label).to_have_text("Connected")
    expect(spinner).to_have_count(0)
    expect(live_status).to_have_text("")
    expect(workspace).to_have_attribute("aria-busy", "false")
    expect(canvas).not_to_have_attribute("inert", "")


def _reset_pane_host_observations(page: Page) -> None:
    page.evaluate(
        """() => {
            const workspace = document.querySelector("[data-viewport-workspace]");
            window.__leikaPaneHostCounts = [
                workspace.querySelectorAll("[data-viewport-pane]").length,
            ];
        }"""
    )


def test_page_switch_keeps_pixels_visible_and_revalidates_a_cached_page(
    leika_server: leika.Server,
    page: Page,
    page_errors: list[str],
) -> None:
    """A cache miss retains the old page; a cache hit precedes its replay."""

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

    page.goto(leika_server.url)
    page.wait_for_selector('[data-viewport-workspace][aria-busy="false"]', timeout=15_000)
    expect(page.locator('[data-viewport-pane-title="main-image"]')).to_have_text("Main image")
    assert _center_pixel(page, "main-image") == old_main_pixel
    settled_badge_width = _connection_badge_width(page)

    _start_pane_host_observer(page)

    # Analysis has never been loaded. Pause its entire server replay and prove
    # the outgoing page remains painted until the new target is ready.
    with leika_server.atomic():
        _tab(page, "Analysis").click()
        page.wait_for_timeout(50)
        expect(_tab(page, "Analysis")).to_have_attribute("aria-selected", "true")
        expect(page.locator('[data-viewport-pane-title="main-image"]')).to_have_text("Main image")
        assert _center_pixel(page, "main-image") == old_main_pixel
        _assert_no_empty_workspace(page)

        _assert_page_refreshing(page, True)
        assert _connection_badge_width(page) < settled_badge_width

    expect(page.locator('[data-viewport-pane-title="analysis-image"]')).to_have_text(
        "Analysis image"
    )
    _assert_page_refreshing(page, False)
    assert _center_pixel(page, "analysis-image") == analysis_pixel
    _assert_no_empty_workspace(page)

    # Update Main while its stream is inactive. On return, pause replay again:
    # the previously loaded model must be available from the browser cache,
    # then reconcile to the authoritative inactive updates after replay.
    main.update(np.full((16, 16, 4), latest_main_pixel, dtype=np.uint8))
    main.title = "Updated main image"
    _reset_pane_host_observations(page)
    with leika_server.atomic():
        _tab(page, "Main").click()
        page.wait_for_timeout(50)
        expect(_tab(page, "Main")).to_have_attribute("aria-selected", "true")
        expect(page.locator('[data-viewport-pane-title="main-image"]')).to_have_text("Main image")
        assert _center_pixel(page, "main-image") == old_main_pixel
        _assert_no_empty_workspace(page)
        _assert_page_refreshing(page, True)
        assert _connection_badge_width(page) < settled_badge_width

    expect(page.locator('[data-viewport-pane-title="main-image"]')).to_have_text(
        "Updated main image"
    )
    _assert_page_refreshing(page, False)
    page.wait_for_function(
        """async ([paneId, expected]) => {
            const image = document.querySelector(
                '[data-viewport-pane-content="' + paneId + '"] img',
            );
            if (image === null) return false;
            await image.decode();
            const canvas = document.createElement("canvas");
            canvas.width = image.naturalWidth;
            canvas.height = image.naturalHeight;
            const context = canvas.getContext("2d", {willReadFrequently: true});
            context.drawImage(image, 0, 0);
            const actual = Array.from(
                context.getImageData(
                    Math.floor(canvas.width / 2),
                    Math.floor(canvas.height / 2),
                    1,
                    1,
                ).data,
            );
            return actual.every((value, index) => value === expected[index]);
        }""",
        arg=["main-image", latest_main_pixel],
        timeout=5_000,
    )
    _assert_no_empty_workspace(page)
    assert page_errors == []


def test_a_browser_that_loaded_plotly_reconnects_on_another_page(
    leika_server: leika.Server, page: Page, page_errors: list[str]
) -> None:
    go = pytest.importorskip("plotly.graph_objects")
    label = page.locator("[data-leika-connection-label]")

    def declare(server: leika.Server) -> None:
        plots = server.pages.add("Plots", page_id="plots")
        plots.panes.add_plotly(go.Figure(go.Scatter(y=[3, 4])), pane_id="plot")

    declare(leika_server)
    page.goto(leika_server.url)
    page.wait_for_selector('[data-viewport-workspace][aria-busy="false"]', timeout=15_000)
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
    assert page_errors == []
