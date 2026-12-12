from __future__ import annotations

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import MARK, NO_SOCKET, box, center, drag, find_gui_input, open_leika, wait_until

SCROLL_METRICS = "e => ({clientHeight: e.clientHeight, scrollHeight: e.scrollHeight})"


def assert_inside_viewport(page: Page, locator: Locator) -> None:
    # A resize reaches the panel through a ResizeObserver and a React commit,
    # which may follow Playwright's reply, so this polls.
    page.wait_for_function(
        """element => {
          const bounds = element.getBoundingClientRect();
          return element.isConnected && bounds.left >= -0.5 && bounds.top >= -0.5 &&
            bounds.right <= window.innerWidth + 0.5 && bounds.bottom <= window.innerHeight + 0.5;
        }""",
        arg=locator.element_handle(),
    )


@pytest.mark.parametrize("width", [320, 960])
def test_oversized_labels_stay_inside_the_panel_and_ellipsize(width, leika_server, gui, page):
    kinds = ("button", "button-group", "toggle-group", "folder", "tabs", "image")
    labels = {kind: f"{kind}_" + "A_very_long_option_or_label_" * 6 for kind in kinds}
    gui.add_button(labels["button"])
    gui.add_button((labels["button-group"], "Short"), label="Buttons")
    gui.add_toggle((labels["toggle-group"], "Short"), label="Toggles")
    with gui.add_folder(labels["folder"]):
        gui.add_text("Child", "OK")
    tabs = gui.add_tab_group()
    with tabs.add_tab(labels["tabs"]):
        gui.add_text("Child", "OK")
    with tabs.add_tab("Short"):
        gui.add_text("Other", "OK")
    gui.add_image(np.zeros((8, 8, 3), dtype=np.uint8), label=labels["image"])

    page.set_viewport_size({"width": width, "height": 700})
    open_leika(page, leika_server.url)
    for value in labels.values():
        label = page.get_by_text(value, exact=True)
        expect(label).to_have_css("text-overflow", "ellipsis")
        expect(label).to_have_css("white-space", "nowrap")
        assert label.evaluate("element => element.scrollWidth > element.clientWidth")
        assert label.evaluate(
            """element => {
              const bounds = element.getBoundingClientRect();
              const panel = document.querySelector('[data-testid="control-panel"]');
              const left = panel?.getBoundingClientRect().left ?? 0;
              const right = panel?.getBoundingClientRect().right ?? window.innerWidth;
              return bounds.left >= left && bounds.right <= right;
            }"""
        ), value


def shown_height(page: Page, sheet: Locator) -> float:
    """How much of the phone sheet is in the window: it folds by sliding
    down, keeping its height."""
    return page.viewport_size["height"] - box(sheet)["y"]  # type: ignore[index]


def assert_scrolls_only_down(page: Page, body: Locator) -> None:
    """A panel body scrolls only down: a row wider than it cannot slide the
    controls sideways, and a scroll that reaches its end stays in it rather
    than moving what is behind."""
    page.mouse.move(*center(body))
    page.mouse.wheel(400, 0)
    page.wait_for_timeout(100)
    scrolled = body.evaluate("e => [e.scrollLeft, getComputedStyle(e).overscrollBehaviorY]")
    assert scrolled == [0, "contain"], scrolled


@pytest.mark.parametrize("layout", ["floating", "left", "right"])
def test_a_tall_panel_scrolls_its_body_inside_the_viewport(layout, leika_server, gui, page):
    gui.configure_theme(control_layout=layout, theme="dark")  # type: ignore[arg-type]
    for index in range(60):
        gui.add_checkbox(f"Control {index + 1}", initial_value=index % 2 == 0)
    gui.add_html('<div style="width: 900px">A row wider than the panel</div>')
    page.set_viewport_size({"width": 1440, "height": 900})
    open_leika(page, leika_server.url)
    panel = page.get_by_test_id("control-panel")
    expect(panel).to_have_attribute("data-leika-placement", layout)
    last = page.get_by_text("Control 60", exact=True)
    body = panel.locator("[data-leika-panel-body]")
    expect(last).to_be_attached()

    assert_inside_viewport(page, panel)
    assert_inside_viewport(page, body)
    if layout == "floating":
        bounds = box(panel)
        assert abs(bounds["y"] - 15.0) <= 0.5
        assert bounds["height"] <= 900 - 30 + 0.5
    metrics = body.evaluate(SCROLL_METRICS)
    assert 0 < metrics["clientHeight"] < metrics["scrollHeight"], metrics
    expect(last).not_to_be_in_viewport()
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport()
    assert body.evaluate("element => element.scrollTop > 0")
    assert_scrolls_only_down(page, body)
    # A tablet-sized window still holds the whole panel.
    page.set_viewport_size({"width": 800, "height": 700})
    assert_inside_viewport(page, panel)


def test_a_floating_panel_dragged_low_stays_in_the_window_and_the_canvas_never_scrolls(
    leika_server, gui, page
):
    """Low on the canvas, a floating panel's body scrolls within the window,
    and keyboard focus on a control low in it scrolls only that body."""
    gui.configure_theme(control_layout="floating", theme="dark")
    for index in range(30):
        gui.add_checkbox(f"Control {index + 1}", initial_value=True)
    open_leika(page, leika_server.url)
    panel = page.get_by_test_id("control-panel")
    handle = page.get_by_test_id("control-panel-handle")
    start = center(handle)
    drag(page, start, (start[0] - 200.0, start[1] + 100.0), (start[0] - 300.0, 450.0))
    bounds = box(panel)
    assert bounds["y"] == pytest.approx(450.0 - start[1] + 15.0, abs=2.0)
    assert bounds["y"] + bounds["height"] <= 700 - 15 + 0.5

    page.get_by_role("checkbox", name="Control 30", exact=True).focus()
    expect(page.get_by_role("checkbox", name="Control 30", exact=True)).to_be_in_viewport()
    scrolled = page.evaluate(
        """() => [...document.querySelectorAll("*")]
            .filter(e => (e.scrollTop || e.scrollLeft) && !e.matches("[data-leika-panel-body]"))
            .map(e => e.outerHTML.slice(0, 80))"""
    )
    assert scrolled == []
    assert box(panel) == pytest.approx(bounds, abs=0.5)

    # Dragged down to its header, it keeps the header whole.
    drag(page, center(handle), (center(handle)[0], 690.0))
    assert box(panel)["height"] == pytest.approx(box(handle)["height"], abs=0.5)


def test_the_phone_sheet_folds_scrolls_and_remembers_its_state(gui, leika_page):
    page = leika_page
    with gui.add_folder("First folder"):
        gui.add_slider("Spacing", min=0.0, max=1.0, step=0.01, initial_value=0.5)
        gui.add_text("Note", initial_value="")
    with gui.add_folder("Second folder"):
        gui.add_vector("Vector", initial_value=(1.0, 2.0, 3.0))
    with gui.add_folder("Tall section"):
        for index in range(36):
            gui.add_checkbox(f"Tall control {index + 1}", initial_value=True)
    gui.add_html('<div style="width: 900px">A row wider than the sheet</div>')
    last = page.get_by_text("Tall control 36", exact=True)
    expect(last).to_be_attached()

    page.set_viewport_size({"width": 420, "height": 700})
    expect(page.get_by_test_id("control-panel")).to_have_count(0)
    sheet = page.locator("[data-leika-bottom-panel]")
    # Full width, as a bottom sheet on a phone is.
    bounds = box(sheet)
    assert (bounds["x"], bounds["width"]) == pytest.approx((0, 420), abs=0.5)
    assert abs(bounds["y"] + bounds["height"] - 700) <= 1.0

    handle = sheet.locator("[data-leika-bottom-panel-handle]")
    body = sheet.locator("[data-leika-panel-body]")
    title = sheet.locator("[data-leika-page-title]")
    expect(sheet).to_have_role("complementary")
    expect(sheet).to_have_accessible_name("Controls")
    # Open, its fold button is bare until hovered, like the header's others.
    expect(handle).to_have_attribute("aria-expanded", "true")
    page.mouse.move(10, 10)
    expect(handle).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    expect(body).to_have_attribute("id", handle.get_attribute("aria-controls") or "")
    # The header starts with Leika's mark at the body's inset.
    inset = body.evaluate(
        "e => e.getBoundingClientRect().left + parseFloat(getComputedStyle(e).paddingLeft)"
    )
    assert abs(box(sheet.locator(MARK))["x"] - inset) <= 0.5
    expect(title).to_be_visible()

    # A fold hides the body without unmounting it, so what was typed stays.
    note = find_gui_input(page, "Note")
    note.fill("half-typed")
    handle.click()
    expect(handle).to_have_attribute("aria-expanded", "false")
    expect(body).to_be_hidden()
    handle.click()
    expect(note).to_have_value("half-typed")

    # Folded and unfolded, the sheet keeps its state across a reload.
    for expanded in ("false", "true"):
        handle.click()
        expect(handle).to_have_attribute("aria-expanded", expanded)
        if expanded == "false":
            expect(body).to_be_hidden()
        page.reload()
        expect(handle).to_have_attribute("aria-expanded", expanded)
    expect(last).to_be_attached()
    expect(body).to_be_visible()

    # The body scrolls under a handle that stays put.
    metrics = body.evaluate(SCROLL_METRICS)
    assert 0 < metrics["clientHeight"] < metrics["scrollHeight"], metrics
    handle_y = box(handle)["y"]
    expect(last).not_to_be_in_viewport()
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport()
    assert body.evaluate("element => element.scrollTop > 0")
    assert abs(box(handle)["y"] - handle_y) <= 0.5
    assert_scrolls_only_down(page, body)
    expect(page.get_by_text("First folder", exact=True)).to_be_visible()
    expect(page.get_by_text("Second folder", exact=True)).to_be_visible()

    page.set_viewport_size({"width": 240, "height": 700})
    expect(sheet).to_have_css("width", "240px")


def test_the_phone_sheet_clears_the_canvas_and_toasts_and_is_its_header_without_controls(
    leika_server, gui, page
):
    """Folded, the sheet takes its header's height off the canvas's bottom, so
    it covers no pane; open, it is raised over the canvas. Toasts sit above
    it either way. A page without controls shows the header alone, with
    nothing to fold."""
    leika_server.panes.add_image(np.zeros((8, 8, 3), np.uint8), pane_id="image", title="Image")
    gui.add_checkbox("Enabled", initial_value=True)
    leika_server.pages.add("Notes", page_id="notes")
    page.set_viewport_size({"width": 420, "height": 700})
    open_leika(page, leika_server.url)
    sheet = page.locator("[data-leika-bottom-panel]")
    handle = sheet.locator("[data-leika-bottom-panel-handle]")
    header = sheet.locator("[data-leika-panel-header]").locator("..")
    workspace = page.locator("[data-viewport-workspace]")
    handle.click()
    expect(handle).to_have_attribute("aria-expanded", "false")
    folded = box(sheet)
    assert shown_height(page, sheet) == pytest.approx(box(header)["height"], abs=0.5)
    canvas = box(workspace)
    assert canvas["y"] + canvas["height"] == pytest.approx(folded["y"], abs=0.5)

    gui.add_notification("Export finished", auto_close_seconds=None)
    toast = page.locator('[data-slot="toast"]')
    expect(toast).to_be_visible()
    for expanded in ("false", "true"):
        expect(handle).to_have_attribute("aria-expanded", expanded)
        wait_until(lambda: box(toast)["y"] + box(toast)["height"] <= box(sheet)["y"])
        if expanded == "false":
            handle.click()
            # Open, the sheet covers the canvas rather than squeezing it.
            assert box(workspace) == pytest.approx(canvas, abs=0.5)

    page.locator("[data-leika-page-menu]").click()
    page.get_by_role("option", name="Notes", exact=True).click()
    expect(handle).to_have_count(0)
    expect(sheet.locator("[data-leika-panel-body]")).to_be_hidden()
    wait_until(lambda: abs(shown_height(page, sheet) - box(header)["height"]) <= 0.5)


def test_the_phone_sheet_stands_open_until_the_page_is_known_to_have_no_controls(
    leika_server, gui, page
):
    """Until the connection's replay has said which pages have controls, the
    sheet takes a page to have them, so it does not rise as they arrive."""
    gui.add_checkbox("Enabled", initial_value=True)
    leika_server.pages.add("Notes", page_id="notes")
    page.set_viewport_size({"width": 420, "height": 700})
    offline = page.context.new_page()
    try:
        offline.set_viewport_size({"width": 420, "height": 700})
        offline.add_init_script(NO_SOCKET)
        offline.goto(leika_server.url)
        sheet = offline.locator("[data-leika-bottom-panel]")
        expect(sheet).to_be_visible()
        assert shown_height(offline, sheet) == pytest.approx(0.6 * 700, abs=0.5)
    finally:
        offline.close()

    open_leika(page, leika_server.url)
    sheet = page.locator("[data-leika-bottom-panel]")
    expect(page.get_by_text("Enabled", exact=True)).to_be_visible()
    assert shown_height(page, sheet) == pytest.approx(0.6 * 700, abs=0.5)
    page.locator("[data-leika-page-menu]").click()
    page.get_by_role("option", name="Notes", exact=True).click()
    expect(sheet.locator("[data-leika-bottom-panel-handle]")).to_have_count(0)
    header = sheet.locator("[data-leika-panel-header]").locator("..")
    assert shown_height(page, sheet) == pytest.approx(box(header)["height"], abs=0.5)


def test_gui_tabs_switch_in_place_and_keep_inactive_content_mounted_and_live(gui, leika_page):
    page = leika_page
    gui.configure_theme(control_layout="floating", theme="dark")
    tabs = gui.add_tab_group()
    with tabs.add_tab("First mount"):
        gui.add_html("<span data-tab-mount-sentinel>original</span>")
        field = gui.add_text("Nested content", initial_value="ready")
    with tabs.add_tab("Second mount"):
        gui.add_text(None, "Second panel", editable=False, markdown=True)

    panel = page.get_by_test_id("control-panel")
    first_tab = page.get_by_role("tab", name="First mount", exact=True)
    second_tab = page.get_by_role("tab", name="Second mount", exact=True)
    sentinel = page.locator("[data-tab-mount-sentinel]")
    expect(first_tab).to_have_attribute("aria-selected", "true")
    expect(sentinel).to_be_visible()
    textbox = panel.get_by_role("textbox")
    expect(textbox).to_have_value("ready")
    sentinel.evaluate('element => { element.textContent = "preserved"; }')

    # A drag on a tab is not a panel gesture: nothing moves or tears out.
    before = box(panel)
    x, y = center(second_tab)
    drag(page, (x, y), (x, y + 90.0))
    assert box(panel) == pytest.approx(before, abs=0.5)
    expect(panel.get_by_role("tab")).to_have_count(2)

    second_tab.click()
    expect(second_tab).to_have_attribute("aria-selected", "true")
    expect(page.get_by_text("Second panel", exact=True)).to_be_visible()
    expect(sentinel).to_be_hidden()
    expect(sentinel).to_have_text("preserved")
    field.value = "updated"
    first_tab.click()
    expect(sentinel).to_be_visible()
    expect(sentinel).to_have_text("preserved")
    expect(textbox).to_have_value("updated")


def test_a_narrow_panel_wraps_its_tabs_and_its_option_rows(leika_server, gui, page):
    """Wrapping rather than scrolling: a tab or option cut off at an edge with
    no scrollbar is one nobody can read or knows is there."""
    gui.configure_theme(theme="dark")
    tabs = gui.add_tab_group()
    tab_labels = (
        "Overview dashboard",
        "Experiment controls",
        "Detailed diagnostics",
        "Export configuration",
    )
    for index, label in enumerate(tab_labels):
        with tabs.add_tab(label):
            gui.add_text(None, f"Panel content {index + 1}", editable=False, markdown=True)
    options = (
        "Interactive preview",
        "Publication quality",
        "Diagnostic overlay",
        "Presentation mode",
    )
    gui.add_button(options, label="Many modes")

    # 320px is the phone layout.
    page.set_viewport_size({"width": 320, "height": 700})
    open_leika(page, leika_server.url)
    strip = page.locator("[data-leika-tabs-list]")
    metrics = strip.evaluate(
        """element => ({
          clientWidth: element.clientWidth,
          scrollWidth: element.scrollWidth,
          lines: new Set([...element.querySelectorAll("[role=tab]")]
            .map(tab => Math.round(tab.getBoundingClientRect().top))).size,
        })"""
    )
    assert metrics["lines"] > 1, metrics
    assert metrics["scrollWidth"] <= metrics["clientWidth"], metrics
    last_tab = page.get_by_role("tab", name=tab_labels[-1], exact=True)
    expect(last_tab).to_be_in_viewport()
    last_tab.click()
    expect(page.get_by_text("Panel content 4", exact=True)).to_be_visible()

    group = page.locator(
        "[data-leika-button-group]", has=page.get_by_role("button", name=options[0])
    )
    assert group.evaluate("element => element.scrollWidth <= element.clientWidth")
    last_option = group.get_by_role("button", name=options[-1], exact=True)
    expect(last_option).to_be_in_viewport()
    assert box(group)["height"] > box(last_option)["height"] * 1.5

    # The wrapped run is one rounded block: only the buttons holding its
    # corners round them, whichever line they landed on. The run re-measures
    # its lines after each re-wrap, such as one a font load causes.
    def corners() -> tuple[list[list[bool]], list[list[bool]], list[dict]]:
        buttons = group.evaluate(
            """element => [...element.querySelectorAll("[data-leika-button]")].map(button => {
              const style = getComputedStyle(button);
              return {
                top: Math.round(button.getBoundingClientRect().top),
                corners: [style.borderTopLeftRadius, style.borderTopRightRadius,
                          style.borderBottomLeftRadius, style.borderBottomRightRadius]
                  .map(radius => radius !== "0px"),
              };
            })"""
        )
        tops = [button["top"] for button in buttons]
        first_line_end = tops.count(tops[0]) - 1
        last_line_start = tops.index(tops[-1])
        assert last_line_start > 0, tops
        expected = [
            [
                index == 0,
                index == first_line_end,
                index == last_line_start,
                index == len(buttons) - 1,
            ]
            for index in range(len(buttons))
        ]
        return [button["corners"] for button in buttons], expected, buttons

    wait_until(lambda: (placed := corners())[0] == placed[1])
    actual, expected, buttons = corners()
    assert actual == expected, buttons
    last_option.click()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_nested_sections_expand_and_collapse(gui, leika_page):
    page = leika_page
    with gui.add_folder("Outer section"):
        gui.add_text("Outer input", initial_value="outer")
        with gui.add_folder("Inner section"):
            gui.add_slider("Inner input", min=0.0, max=1.0, step=0.1, initial_value=0.5)
            with gui.add_folder("Deep section"):
                gui.add_checkbox("Deep input", initial_value=True)
    with gui.add_folder("Sibling section"):
        gui.add_text("Sibling input", initial_value="sibling")

    def section(name: str) -> Locator:
        return page.get_by_text(name, exact=True).locator(
            "xpath=ancestor::*[@data-leika-section][1]"
        )

    names = ("Outer section", "Inner section", "Deep section", "Sibling section")
    # Nesting is structural: each section contains the ones below it.
    for name, nested in zip(names, (2, 1, 0, 0)):
        outer = section(name)
        expect(outer).to_have_attribute("data-slot", "accordion")
        expect(outer.locator("[data-leika-section]")).to_have_count(nested)
        trigger = outer.locator("[data-leika-section-trigger]").first
        contents = outer.locator("[data-leika-section-contents]").first
        expect(trigger).to_have_attribute("data-slot", "accordion-trigger")
        expect(trigger).to_have_attribute("type", "button")
        expect(trigger).to_have_attribute("aria-expanded", "true")
        expect(contents).to_have_attribute("data-slot", "accordion-content")
        expect(contents).to_have_attribute("id", trigger.get_attribute("aria-controls") or "")
        expect(contents).to_have_attribute("role", "region")
        expect(contents).to_have_attribute("aria-labelledby", trigger.get_attribute("id") or "")
        expect(trigger.locator('[data-slot="accordion-trigger-icon"]:visible')).to_have_count(1)
        assert contents.evaluate("el => getComputedStyle(el).borderLeftWidth") == "0px"
        # The rows sit in a rounded outline, like a pane's.
        frame = contents.locator("xpath=./div/div")
        expect(frame).to_have_css("border-top-width", "1px")
        pane_radius = frame.evaluate(
            """frame => {
              const pane = document.createElement("div");
              pane.style.borderRadius = "var(--leika-pane-radius)";
              frame.append(pane);
              const radius = getComputedStyle(pane).borderTopLeftRadius;
              pane.remove();
              return radius;
            }"""
        )
        assert pane_radius != "0px"
        expect(frame).to_have_css("border-top-left-radius", pane_radius)

    # Enter then Space on one section, Space then Enter on another.
    for name, keys in (
        ("Inner section", ("Enter", "Space")),
        ("Sibling section", ("Space", "Enter")),
    ):
        trigger = section(name).locator("[data-leika-section-trigger]").first
        contents = section(name).locator("[data-leika-section-contents]").first
        trigger.focus()
        page.keyboard.press(keys[0])
        expect(trigger).to_have_attribute("aria-expanded", "false")
        expect(trigger.locator('[data-slot="accordion-trigger-icon"]:visible')).to_have_count(1)
        expect(contents).to_be_hidden()
        page.keyboard.press(keys[1])
        expect(trigger).to_have_attribute("aria-expanded", "true")
        expect(contents).to_be_visible()
