"""Folders and mini forms in the panel: how a folder's title sits among the
rows, what Python changes after a browser opened it, and a mini form's Send."""

from __future__ import annotations

from playwright.sync_api import Locator, Page, expect

from .utils import box, find_gui_input, find_gui_row, wait_until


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


def test_a_folder_title_is_a_shell_pill_whose_name_lines_up_with_the_rows(leika_server, leika_page):
    """A folder's title is drawn like the header's page menu: its height and
    weight, bare until hovered. Its name starts where the labels of the rows
    beside it do, at the top level and inside another folder."""
    page, gui = leika_page, leika_server.gui
    leika_server.pages.add("Analysis", page_id="analysis")
    gui.add_slider("Gain", min=0.0, max=1.0, step=0.1, initial_value=0.5)
    with gui.add_folder("Outer"):
        gui.add_text("Inside", initial_value="")
        with gui.add_folder("Inner"):
            gui.add_text("Deep", initial_value="")
    expect(find_gui_row(page, "Deep")).to_be_visible()

    menu = page.locator("[data-leika-page-menu]")
    for name in ("Outer", "Inner"):
        pill = title(page, name)
        assert box(pill)["height"] == box(menu)["height"]
        expect(pill).to_have_css(
            "font-weight", menu.evaluate("e => getComputedStyle(e).fontWeight")
        )
        expect(pill).to_have_css("background-color", "rgba(0, 0, 0, 0)")

    for name, beside in (("Outer", "Gain"), ("Inner", "Inside")):
        label = find_gui_row(page, beside).locator("label", has_text=beside)
        assert abs(text_left(title(page, name), name) - text_left(label, beside)) < 1, name

    # The pill reaches into the gutter, so it must still be whole on screen.
    panel = box(page.get_by_test_id("control-panel"))
    assert box(title(page, "Outer"))["x"] >= panel["x"]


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
    expect(send).to_have_count(0)
    # Its row goes whole, leaving no empty form to space the panel.
    expect(page.locator("[data-leika-panel-body] form")).to_have_count(0)
    query.visible = True
    expect(send).to_be_enabled()
