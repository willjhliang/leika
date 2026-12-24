"""Folders and mini forms in the panel: how a folder's title sits among the
rows, what Python changes after a browser opened it, what a closed folder
keeps, and a mini form's Send."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import box, find_gui_input, find_gui_row, open_leika, wait_until


def text_left(locator: Locator, text: str) -> float:
    """Where `text`'s glyphs start inside `locator`."""
    return locator.evaluate(
        """(element, text) => {
            const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
            while (walker.nextNode()) {
                const node = walker.currentNode;
                const at = node.data.indexOf(text);
                if (at < 0) continue;
                const range = document.createRange();
                range.setStart(node, at);
                range.setEnd(node, at + text.length);
                return range.getBoundingClientRect().left;
            }
            throw new Error(`no ${text}`);
        }""",
        text,
    )


def title(page: Page, name: str) -> Locator:
    return page.locator("[data-leika-section-trigger]", has_text=name)


def outline_left(pill: Locator) -> float:
    """The left edge of the outline around the pill's folder's rows."""
    return pill.evaluate(
        """pill => pill.closest("[data-leika-section]")
            .querySelector("[data-leika-section-contents] > div")
            .getBoundingClientRect().left"""
    )


def test_a_folder_title_is_a_shell_pill_flush_with_its_outline(leika_server, leika_page):
    """A folder's title is drawn like the header's page menu: its height, bare
    until hovered, and both take a label's weight. Its left edge is its outline's, at the top
    level and inside another folder, so it keeps the panel's margin and its
    name lines up with the labels inside."""
    page, gui = leika_page, leika_server.gui
    leika_server.pages.add("Analysis", page_id="analysis")
    gui.add_slider("Gain", min=0.0, max=1.0, step=0.1, initial_value=0.5)
    with gui.add_folder("Outer"):
        gui.add_text("Inside", initial_value="")
        with gui.add_folder("Inner"):
            gui.add_text("Deep", initial_value="")
    expect(find_gui_row(page, "Deep")).to_be_visible()

    menu = page.locator("[data-leika-page-menu]")
    label = find_gui_row(page, "Gain").locator('[data-slot="field-label"]')
    weight = label.evaluate("e => getComputedStyle(e).fontWeight")
    expect(menu).to_have_css("font-weight", weight)
    for name in ("Outer", "Inner"):
        pill = title(page, name)
        assert box(pill)["height"] == box(menu)["height"]
        expect(pill).to_have_css("font-weight", weight)
        expect(pill).to_have_css("background-color", "rgba(0, 0, 0, 0)")
        assert abs(box(pill)["x"] - outline_left(pill)) < 0.5, name

    # Its name is within the outline's border of the labels inside.
    for name, inside in (("Outer", "Inside"), ("Inner", "Deep")):
        label = find_gui_row(page, inside).locator("label", has_text=inside)
        assert abs(text_left(title(page, name), name) - text_left(label, inside)) <= 1, name

    # The top-level outline, and so the pill, keeps the panel's margin.
    panel = box(page.get_by_test_id("control-panel"))
    assert box(title(page, "Outer"))["x"] - panel["x"] >= 12


def test_python_opens_and_closes_a_folder_in_browsers_already_open(gui, leika_page):
    page = leika_page
    folder = gui.add_folder("Details", expand_by_default=False)
    with folder:
        gui.add_text("Note", initial_value="")
    pill = title(page, "Details")
    expect(pill).to_have_attribute("aria-expanded", "false")
    folder.expand_by_default = True
    expect(pill).to_have_attribute("aria-expanded", "true")
    expect(find_gui_input(page, "Note")).to_be_visible()
    folder.expand_by_default = False
    expect(pill).to_have_attribute("aria-expanded", "false")


def test_a_page_reload_keeps_the_folders_its_viewer_opened_or_closed(leika_server, gui, leika_page):
    """A phone discards a backgrounded tab and loads it again: the folders
    show as the tab's viewer left them, until Python opens or closes one.
    Another tab starts from Python's."""
    page = leika_page
    with gui.add_folder("Open", expand_by_default=True) as opened:
        gui.add_text("Open note", initial_value="")
    with gui.add_folder("Closed", expand_by_default=False):
        gui.add_text("Closed note", initial_value="")

    def expect_expanded(target: Page, open_: str, closed: str) -> None:
        expect(title(target, open_)).to_have_attribute("aria-expanded", "true")
        expect(title(target, closed)).to_have_attribute("aria-expanded", "false")

    title(page, "Open").click()
    title(page, "Closed").click()
    expect_expanded(page, "Closed", "Open")
    page.reload()
    expect_expanded(page, "Closed", "Open")
    other = open_leika(page.context.new_page(), leika_server.url)
    expect_expanded(other, "Open", "Closed")
    other.close()

    # Python's change wins over the viewer's choice, here and after a reload.
    opened.expand_by_default = False
    gui.add_text("Delivered", initial_value="")
    expect(find_gui_input(page, "Delivered")).to_be_visible()
    opened.expand_by_default = True
    expect(title(page, "Open")).to_have_attribute("aria-expanded", "true")
    page.reload()
    expect(title(page, "Open")).to_have_attribute("aria-expanded", "true")


def test_a_closed_folder_or_popup_keeps_its_controls_and_draws_a_plot_only_once_shown(
    gui, leika_page
):
    """Collapsing a folder or closing a popup hides its controls without
    unmounting them, so reopening shows the same elements: a half-typed field,
    a nested folder's state and a plot. A plot changed while hidden draws
    once it shows, at its full size."""
    go = pytest.importorskip("plotly.graph_objects")
    page = leika_page
    with gui.add_folder("Details"):
        gui.add_text("Note", initial_value="")
        with gui.add_folder("Nested", expand_by_default=False):
            gui.add_text("Deep", initial_value="")
        plot = gui.add_plotly(go.Figure(go.Scatter(y=[0, 2, 1])), aspect=2.0)
    with gui.add_folder("Extras", popup=True):
        gui.add_text("Aside", initial_value="")

    drawn = page.locator("[data-leika-section-contents] .js-plotly-plot")
    expect(drawn).to_be_visible(timeout=15_000)
    drawn.evaluate("""p => {
        window.keptPlot = p;
        window.draws = 0;
        p.on("plotly_afterplot", () => window.draws++);
    }""")
    title(page, "Nested").click()
    find_gui_input(page, "Note").fill("half-typed")
    find_gui_input(page, "Note").evaluate("input => { window.keptNote = input; }")
    title(page, "Details").click()
    expect(find_gui_input(page, "Note")).to_be_hidden()
    plot.figure = go.Figure(go.Bar(y=[2, 3, 1]))
    page.wait_for_timeout(500)
    assert page.evaluate("() => window.draws") == 0

    title(page, "Details").click()
    note = find_gui_input(page, "Note")
    expect(note).to_have_value("half-typed")
    assert note.evaluate("input => input === window.keptNote")
    expect(title(page, "Nested")).to_have_attribute("aria-expanded", "true")
    page.wait_for_function("() => window.draws > 0")
    assert drawn.evaluate("p => p === window.keptPlot && p.data[0].type") == "bar"
    width = drawn.evaluate("p => +p.querySelector('.main-svg').getAttribute('width')")
    assert abs(width - box(drawn)["width"]) <= 1, width

    trigger = find_gui_row(page, "Extras").locator("[data-leika-popup-trigger]")
    trigger.click()
    aside = page.locator("[data-leika-popup-popover]").get_by_role("textbox", name="Aside")
    aside.fill("kept")
    aside.evaluate("input => { window.keptAside = input; }")
    page.keyboard.press("Escape")
    expect(aside).to_be_hidden()
    trigger.click()
    expect(aside).to_have_value("kept")
    assert aside.evaluate("input => input === window.keptAside")


def test_a_mini_form_sends_only_while_its_field_takes_input(gui, leika_page):
    """Send is a bare round icon button, like the panel's others. It goes with
    its field's row when the field is hidden, and is disabled while the field
    is disabled or read-only."""
    page = leika_page
    sent: list[str] = []
    with gui.add_form(mini=True) as form:
        query = gui.add_text("Search", initial_value="comets")
    form.on_submit(lambda _: sent.append(query.value))
    send = page.locator("[data-leika-form-send]")

    expect(send).to_be_enabled()
    expect(send).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    size = box(send)
    assert size["width"] == size["height"], size
    radius = send.evaluate("e => parseFloat(getComputedStyle(e).borderTopLeftRadius)")
    assert radius >= size["height"] / 2, radius
    send.click()
    wait_until(lambda: sent == ["comets"])

    for setting in ("disabled", "editable"):
        setattr(query, setting, setting == "disabled")
        expect(send).to_be_disabled()
        setattr(query, setting, setting != "disabled")
        expect(send).to_be_enabled()

    query.visible = False
    expect(send).to_be_hidden()
    # Its row goes whole, leaving no empty form to space the panel.
    expect(page.locator("[data-leika-panel-body] form")).to_be_hidden()
    query.visible = True
    expect(send).to_be_enabled()
