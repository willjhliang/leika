from __future__ import annotations

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import box, center, drag, open_leika, wait_until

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


@pytest.mark.parametrize("layout", ["floating", "left", "right"])
def test_a_tall_panel_scrolls_its_body_inside_the_viewport(layout, leika_server, gui, page):
    gui.configure_theme(control_layout=layout, theme="dark")  # type: ignore[arg-type]
    for index in range(60):
        gui.add_checkbox(f"Control {index + 1}", initial_value=index % 2 == 0)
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
    # A tablet-sized window still holds the whole panel.
    page.set_viewport_size({"width": 800, "height": 700})
    assert_inside_viewport(page, panel)


def test_the_phone_sheet_folds_scrolls_and_remembers_its_state(gui, leika_page):
    page = leika_page
    with gui.add_folder("First folder"):
        gui.add_slider("Spacing", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    with gui.add_folder("Second folder"):
        gui.add_vector("Vector", initial_value=(1.0, 2.0, 3.0))
    with gui.add_folder("Tall section"):
        for index in range(36):
            gui.add_checkbox(f"Tall control {index + 1}", initial_value=True)
    last = page.get_by_text("Tall control 36", exact=True)
    expect(last).to_be_attached()

    page.set_viewport_size({"width": 420, "height": 700})
    expect(page.get_by_test_id("control-panel")).to_have_count(0)
    sheet = page.locator("[data-leika-bottom-panel]")
    bounds = box(sheet)
    assert bounds["x"] >= -0.5
    assert bounds["x"] + bounds["width"] <= 420.5
    assert abs(bounds["y"] + bounds["height"] - 700) <= 1.0

    handle = sheet.locator("[data-leika-bottom-panel-handle]")
    content = sheet.locator(
        ':scope > [data-slot="collapsible"] > [data-slot="collapsible-content"]'
    )
    body = sheet.locator(':scope > [data-slot="collapsible"] [data-leika-panel-body]')
    title = sheet.locator("[data-leika-page-title]")
    expect(handle).to_have_attribute("data-slot", "collapsible-trigger")
    expect(handle.locator("button")).to_have_count(0)
    expect(handle.locator("[data-leika-page-title]")).to_have_count(0)
    expect(content).to_have_attribute("id", handle.get_attribute("aria-controls") or "")
    # The header starts with Leika's mark at the content's inset.
    inset = body.evaluate(
        "e => e.getBoundingClientRect().left + parseFloat(getComputedStyle(e).paddingLeft)"
    )
    assert abs(box(sheet.locator("[data-leika-logo]"))["x"] - inset) <= 0.5
    expect(title).to_be_visible()

    # Folded and unfolded, the sheet keeps its state across a reload.
    for expanded in ("false", "true"):
        handle.click()
        expect(handle).to_have_attribute("aria-expanded", expanded)
        if expanded == "false":
            expect(content).to_be_hidden()
        page.reload()
        expect(handle).to_have_attribute("aria-expanded", expanded)
    expect(last).to_be_attached()
    expect(body).to_be_visible()
    expect(body.locator("[data-leika-bottom-panel-handle]")).to_have_count(0)

    # The body scrolls under a handle that stays put.
    metrics = body.evaluate(SCROLL_METRICS)
    assert 0 < metrics["clientHeight"] < metrics["scrollHeight"], metrics
    handle_y = box(handle)["y"]
    expect(last).not_to_be_in_viewport()
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport()
    assert body.evaluate("element => element.scrollTop > 0")
    assert abs(box(handle)["y"] - handle_y) <= 0.5
    expect(page.get_by_text("First folder", exact=True)).to_be_visible()
    expect(page.get_by_text("Second folder", exact=True)).to_be_visible()

    page.set_viewport_size({"width": 240, "height": 700})
    bounds = box(sheet)
    assert bounds["x"] >= -0.5
    assert bounds["x"] + bounds["width"] <= 240.5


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
        expect(frame).to_have_css("border-top-left-radius", "10px")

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
