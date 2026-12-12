from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import find_gui_row

ACTIVE = "data-leika-hover-scroll-active"
OVERFLOW = "data-leika-hover-scroll-overflow"
AWAY = (800, 650)
OPEN_MENU = '[data-open]:is([data-slot="select-content"], [data-slot="combobox-content"])'


@pytest.fixture()
def browser_context_args(browser_context_args: dict) -> dict:
    return {**browser_context_args, "reduced_motion": "no-preference"}


def wait_for_shift(page: Page, content: Locator, pixels: float) -> None:
    """Wait until the hover animation has slid `content` left by `pixels`."""
    page.wait_for_function(
        """([element, pixels]) => {
          const transform = getComputedStyle(element).transform;
          return transform !== "none" && new DOMMatrixReadOnly(transform).m41 < -pixels;
        }""",
        arg=[content.element_handle(), pixels],
    )


def test_overflowing_read_only_text_scrolls_only_while_hovered(gui, leika_page):
    long_value = "A read-only value long enough to overflow its narrow control panel row"
    summary = gui.add_text("Summary", long_value, editable=False)
    gui.add_text("Result", "OK", editable=False)

    def surface(label: str) -> Locator:
        return find_gui_row(leika_page, label).locator(
            "[data-leika-text-reading] [data-leika-hover-scroll]"
        )

    long_text = surface("Summary")
    content = long_text.locator("[data-leika-hover-scroll-content]")
    expect(long_text).to_have_attribute(OVERFLOW, "")
    expect(surface("Result")).not_to_have_attribute(OVERFLOW, "")
    assert content.evaluate("element => element.scrollWidth > element.parentElement.clientWidth")
    expect(long_text).to_have_css("overflow", "hidden")
    expect(long_text).not_to_have_attribute(ACTIVE, "")

    long_text.hover()
    expect(long_text).to_have_attribute(ACTIVE, "")
    wait_for_shift(leika_page, content, 20)

    # Changing the words, removing the overflow and restoring it all happen
    # under the same stationary pointer.
    replacement = "A different read-only value that still overflows the same narrow row"
    summary.value = replacement
    expect(content).to_have_text(replacement)
    assert long_text.evaluate("element => element.matches(':hover')")
    expect(long_text).to_have_attribute(ACTIVE, "")
    summary.value = "OK"
    expect(content).to_have_text("OK")
    expect(long_text).not_to_have_attribute(OVERFLOW, "")
    expect(long_text).not_to_have_attribute(ACTIVE, "")
    expect(content).to_have_css("transform", "none")
    summary.value = long_value
    expect(long_text).to_have_attribute(OVERFLOW, "")
    expect(long_text).to_have_attribute(ACTIVE, "")
    wait_for_shift(leika_page, content, 2)

    leika_page.mouse.move(*AWAY)
    expect(long_text).not_to_have_attribute(ACTIVE, "")
    expect(content).to_have_css("transform", "none")


def test_right_to_left_text_clips_its_end_and_travels_from_its_start(gui, leika_page):
    # "A read-only value long enough to overflow its narrow control panel row"
    gui.add_text(
        "Summary", "قيمة للقراءة فقط طويلة بما يكفي لتتجاوز صف لوحة التحكم الضيق", editable=False
    )
    surface = find_gui_row(leika_page, "Summary").locator(
        "[data-leika-text-reading] [data-leika-hover-scroll]"
    )
    content = surface.locator("[data-leika-hover-scroll-content]")
    expect(surface).to_have_attribute(OVERFLOW, "")
    expect(content).to_have_css("direction", "rtl")
    edges = """element => {
      const box = element.getBoundingClientRect();
      const frame = element.parentElement.getBoundingClientRect();
      return [box.left - frame.left, box.right - frame.right];
    }"""
    # At rest the start, on the right, shows and the ellipsis takes the left.
    assert abs(content.evaluate(edges)[1]) < 1

    # The hover carries the line rightwards until its end, on the left, shows.
    surface.hover()
    expect(surface).to_have_attribute(ACTIVE, "")
    leika_page.wait_for_function(
        """element => {
          const transform = getComputedStyle(element).transform;
          const box = element.getBoundingClientRect();
          const frame = element.parentElement.getBoundingClientRect();
          return transform !== "none" && new DOMMatrixReadOnly(transform).m41 > 20
            && box.left > frame.left - 1;
        }""",
        arg=content.element_handle(),
    )
    leika_page.mouse.move(*AWAY)
    expect(content).to_have_css("transform", "none")


@pytest.mark.parametrize("searchable", [False, True])
def test_checklist_and_open_selection_option_use_the_same_hover_cycle(searchable, gui, leika_page):
    # Longer than the 32rem an open menu may widen to, so the option overflows.
    value = (
        "A shared long value that overflows the checklist row, the closed trigger, "
        "and the open menu even at its widest"
    )
    gui.add_list("Tasks", [value], frozen=True, mark="check")
    gui.add_dropdown("Choice", options=("Short", value), searchable=searchable)

    def expect_shared_cycle(surface: Locator) -> None:
        expect(surface).to_have_attribute(OVERFLOW, "")
        content = surface.locator("[data-leika-hover-scroll-content]")
        expect(content).to_have_css("text-overflow", "ellipsis")
        expect(content).to_have_css("white-space", "nowrap")
        surface.hover()
        expect(surface).to_have_attribute(ACTIVE, "")
        wait_for_shift(leika_page, content, 2)
        leika_page.mouse.move(*AWAY)
        expect(surface).not_to_have_attribute(ACTIVE, "")
        expect(content).to_have_css("text-overflow", "ellipsis")

    expect_shared_cycle(
        find_gui_row(leika_page, "Tasks").locator(
            "[data-leika-list-entry] [data-leika-hover-scroll]"
        )
    )
    trigger = find_gui_row(leika_page, "Choice").get_by_role("combobox")

    def open_menu() -> None:
        trigger.click()
        leika_page.mouse.move(*AWAY)
        # Its entrance slides the options into place, so a hover mid-way can
        # land beside the text.
        expect(leika_page.locator(OPEN_MENU)).to_have_css("scale", "none")

    open_menu()
    option = leika_page.get_by_role("option", name=value, exact=True)
    expect_shared_cycle(option.locator("[data-leika-hover-scroll]"))
    # Selected, the value cycles in the closed trigger and beside its checkmark.
    option.click()
    leika_page.mouse.move(*AWAY)
    expect_shared_cycle(trigger.locator("[data-leika-hover-scroll]"))
    open_menu()
    expect_shared_cycle(option.locator("[data-leika-hover-scroll]"))
    assert option.evaluate("element => element.scrollWidth <= element.clientWidth")


def test_editable_radio_text_scrolls_on_hover_but_clicks_from_its_prefix(gui, leika_page):
    gui.add_list(
        "Editable",
        ["An editable value long enough to travel well beyond its narrow field"],
        mark="radio",
    )
    field = leika_page.locator("[data-leika-list-entry]")
    handle = field.element_handle()
    expect(field).to_have_attribute("data-leika-hover-scroll-input", "")
    assert field.evaluate("input => input.scrollWidth > input.clientWidth")
    expect(field).to_have_css("text-overflow", "ellipsis")

    def scroll_left() -> float:
        return field.evaluate("input => input.scrollLeft")

    field.hover()
    expect(field).to_have_attribute(ACTIVE, "")
    expect(field).to_have_css("text-overflow", "clip")
    leika_page.wait_for_function("input => input.scrollLeft > 20", arg=handle)

    # The moving suffix is only paint: pointer-down restores the field before
    # the native caret hit-test, and focus keeps the animation from resuming.
    field.click(position={"x": 34, "y": 12})
    assert field.evaluate("input => input === document.activeElement")
    assert field.evaluate("input => input.selectionStart") <= 1
    assert scroll_left() < 1
    expect(field).not_to_have_attribute(ACTIVE, "")
    expect(field).to_have_css("text-overflow", "ellipsis")
    leika_page.wait_for_timeout(800)
    assert scroll_left() < 1

    # Once focused, a pointer-down leaves a manually scrolled field alone.
    read_state = "input => [input.scrollLeft, input.selectionStart, input.selectionEnd]"
    field.evaluate(
        """input => {
          input.setSelectionRange(input.value.length, input.value.length);
          input.scrollLeft = input.scrollWidth;
        }"""
    )
    focused = field.evaluate(read_state)
    assert focused[0] > 20
    field.dispatch_event(
        "pointerdown", {"bubbles": True, "cancelable": True, "pointerType": "mouse"}
    )
    assert field.evaluate(read_state) == focused

    field.press("Tab")
    leika_page.wait_for_timeout(50)
    assert scroll_left() < 1
    # Blurred under the pointer, the field animates again; focusing it resets
    # the scroll, read after the frames in which WebKit may reveal the caret.
    expect(field).to_have_attribute(ACTIVE, "")
    leika_page.wait_for_function("input => input.scrollLeft > 20", arg=handle)
    field.focus()
    expect(field).not_to_have_attribute(ACTIVE, "")
    settled = field.evaluate(
        """input => new Promise(resolve => requestAnimationFrame(
          () => requestAnimationFrame(() => resolve(input.scrollLeft))))"""
    )
    assert settled < 1
    assert scroll_left() < 1
