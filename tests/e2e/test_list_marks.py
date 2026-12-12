"""Lists marked as a checklist or radio choice, from what is drawn and clicked
to what Python reads; ``test_gui.py`` pins what the handle makes of a value."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import box, center, drag, find_gui_row, record_frames, recorded_frames, wait_until


def entries(page: Page) -> Locator:
    return page.locator("[data-leika-list-entry]")


def marks(page: Page) -> Locator:
    return page.locator("[data-leika-list-mark]")


def drag_entry(page: Page, source: int, target: int) -> None:
    """Drag the entry at 1-based `source` by its grip onto row `target`."""
    rows = page.locator("[data-leika-list-item]")
    rows.nth(source - 1).hover()
    grip = center(page.get_by_label(f"Reorder entry {source}"))
    drag(page, grip, (grip[0], center(rows.nth(target - 1))[1]))


def assert_radio_shape(radio: Locator) -> None:
    shape = radio.evaluate(
        """radio => {
          const root = radio.closest('[data-slot="radio-group-item"]');
          const dot = root.querySelector('[data-slot="radio-group-indicator"] span');
          const style = getComputedStyle(root);
          return {
            width: style.width,
            height: style.height,
            radius: parseFloat(style.borderRadius),
            dotWidth: getComputedStyle(dot).width,
            dotHeight: getComputedStyle(dot).height,
          };
        }"""
    )
    assert shape.pop("radius") >= 8, shape
    assert shape == {"width": "16px", "height": "16px", "dotWidth": "8px", "dotHeight": "8px"}


def test_a_tick_is_reported_with_the_words_it_is_against(gui, leika_page):
    """An empty checklist, with no item to copy the shape from, still reads
    the browser's entries as pairs."""
    items = gui.add_list("Preflight", ["Fuel", ("Doors", True), "Lights"], mark="check")
    empty = gui.add_list("Tasks", mark="check")
    boxes = find_gui_row(leika_page, "Preflight").locator("[data-leika-list-mark]")
    expect(boxes).to_have_count(3)
    expect(boxes.nth(0)).not_to_be_checked()
    expect(boxes.nth(1)).to_be_checked()

    boxes.nth(0).click()
    wait_until(lambda: items.value[0] == ("Fuel", True))
    assert items.value == (("Fuel", True), ("Doors", True), ("Lights", False))
    assert items.marked == ("Fuel", "Doors")
    boxes.nth(1).click()
    wait_until(lambda: items.marked == ("Fuel",))

    items.value = [("Fuel", False), ("Doors", False), ("Lights", True)]
    expect(boxes.nth(2)).to_be_checked()
    expect(boxes.nth(0)).not_to_be_checked()

    tasks = find_gui_row(leika_page, "Tasks")
    tasks.locator("[data-leika-list-add]").click()
    wait_until(lambda: empty.value == (("", False),))
    assert all(isinstance(item, tuple) for item in empty.value)
    tasks.locator("[data-leika-list-entry]").first.fill("Write the draft")
    tasks.locator("[data-leika-list-mark]").first.click()
    wait_until(lambda: empty.marked == ("Write the draft",))


def test_a_radio_list_selects_one_and_keeps_editing_keys_for_its_fields(gui, leika_page):
    choices = gui.add_list("Density", [("Default", True), "Comfortable", "Compact"], mark="radio")
    radios = marks(leika_page)
    editor = entries(leika_page).nth(1)
    expect(radios).to_have_count(3)

    # In a field, every arrow is an editing key, never radio navigation.
    for key, caret in (
        ("ArrowLeft", 0),
        ("ArrowRight", len("Comfortable")),
        ("ArrowUp", 3),
        ("ArrowDown", 3),
    ):
        editor.focus()
        editor.evaluate("(input, caret) => input.setSelectionRange(caret, caret)", caret)
        editor.press(key)
        expect(editor).to_be_focused()
        if key in ("ArrowLeft", "ArrowRight"):
            assert editor.evaluate("input => input.selectionStart") == caret
        expect(radios.nth(0)).to_be_checked()
        assert choices.marked == ("Default",)

    # On a radio, the native group moves selection and focus.
    radios.nth(0).focus()
    radios.nth(0).press("ArrowRight")
    wait_until(lambda: choices.marked == ("Comfortable",))
    expect(radios.nth(1)).to_be_focused()
    expect(radios.nth(1)).to_be_checked()

    # Selecting one clears the previous selection.
    radios.nth(0).click()
    wait_until(
        lambda: choices.value == (("Default", True), ("Comfortable", False), ("Compact", False))
    )
    expect(radios.nth(0)).to_be_checked()
    expect(radios.nth(1)).not_to_be_checked()
    assert_radio_shape(radios.nth(0))
    # Pressing the selected radio cannot empty the selection.
    radios.nth(0).click()
    assert choices.marked == ("Default",)

    # Python can still choose another item, or none.
    choices.value = ["Default", "Comfortable", ("Compact", True)]
    expect(radios.nth(2)).to_be_checked()
    expect(radios.nth(0)).not_to_be_checked()
    assert choices.marked == ("Compact",)
    choices.value = ["Default", "Comfortable", "Compact"]
    expect(radios.nth(2)).not_to_be_checked()
    assert choices.marked == ()

    # A whole gesture dispatched in one turn, before React can render a move:
    # the release must read the event's pointer, not a closure from the last render.
    choices.value = [("Default", True), "Comfortable", "Compact"]
    expect(radios.nth(0)).to_be_checked()
    rows = leika_page.locator("[data-leika-list-item]")
    grip = leika_page.get_by_label("Reorder entry 1")
    x, start_y = center(grip)
    grip.evaluate(
        """(element, point) => {
          const common = {
            bubbles: true, pointerId: 41, pointerType: "mouse", isPrimary: true, button: 0,
          };
          const at = (y, buttons) => ({...common, buttons, clientX: point.x, clientY: y});
          element.dispatchEvent(new PointerEvent("pointerdown", at(point.startY, 1)));
          window.dispatchEvent(new PointerEvent("pointermove", at(point.endY, 1)));
          window.dispatchEvent(new PointerEvent("pointerup", at(point.endY, 0)));
        }""",
        {"x": x, "startY": start_y, "endY": center(rows.nth(2))[1]},
    )
    wait_until(
        lambda: choices.value == (("Comfortable", False), ("Compact", False), ("Default", True))
    )


@pytest.mark.parametrize("mark", ["check", "radio"])
def test_a_mark_travels_with_its_entry(mark, gui, leika_page):
    """A row carries an answer, so a reorder moves the pair; ticks left at
    their row numbers would answer a different question."""
    items = gui.add_list("Tasks", [("Write", True), ("Review", False), ("Ship", False)], mark=mark)
    expect(marks(leika_page)).to_have_count(3)
    drag_entry(leika_page, 1, 3)
    wait_until(lambda: items.value == (("Review", False), ("Ship", False), ("Write", True)))
    expect(marks(leika_page).nth(2)).to_be_checked()
    # Retyping keeps the mark; removing takes it along; a new entry is unmarked.
    entries(leika_page).nth(2).fill("Written")
    wait_until(lambda: items.value[2] == ("Written", True))
    leika_page.locator("[data-leika-list-item]").nth(2).hover()
    leika_page.get_by_label("Remove entry 3").click()
    wait_until(lambda: items.value == (("Review", False), ("Ship", False)))
    assert items.marked == ()
    leika_page.locator("[data-leika-list-add]").click()
    wait_until(lambda: items.value[-1] == ("", False))


def test_no_box_is_caught_half_filled_when_an_entry_lands(gui, leika_page):
    """Rows are keyed by place, so a reorder rewrites what each holds; a box
    easing between colours would show one item's tick on another. The two
    "Write" entries rule out keying rows by their words instead."""
    items = gui.add_list(
        "Tasks", [("Write", True), ("Write", False), ("Ship", False)], mark="check"
    )
    rows = leika_page.locator("[data-leika-list-item]")
    expect(rows).to_have_count(3)
    rows.first.hover()
    grip_x, grip_y = center(leika_page.get_by_label("Reorder entry 1"))
    last = box(rows.nth(2))
    leika_page.mouse.move(grip_x, grip_y)
    leika_page.mouse.down()
    leika_page.mouse.move(grip_x, last["y"] + last["height"] / 2, steps=8)
    # Watching starts before the drop, whose next frames are the ones in question.
    record_frames(
        leika_page,
        """() => [...document.querySelectorAll("[data-leika-list-mark]")]
          .map(box => getComputedStyle(box).backgroundColor)""",
    )
    leika_page.mouse.up()
    wait_until(lambda: items.value == (("Write", False), ("Ship", False), ("Write", True)))
    leika_page.wait_for_timeout(600)
    # Translucent paints carry their alpha after a slash.
    alphas = [
        float(paint.split("/")[1].strip(" )"))
        for frame in recorded_frames(leika_page)
        for paint in frame
        if "/" in paint
    ]
    half_filled = [alpha for alpha in alphas if 0.01 < alpha < 0.99]
    assert half_filled == [], f"{len(half_filled)} half-filled box paints"
    expect(marks(leika_page).nth(2)).to_be_checked()
    expect(marks(leika_page).nth(0)).not_to_be_checked()


@pytest.mark.parametrize("mark", ["check", "radio"])
def test_a_frozen_list_is_answered_by_clicking_its_words(mark, gui, leika_page):
    """Frozen fixes the words, number and order: the entries are plain labels,
    which are a larger target than the mark itself, and no list controls are
    drawn. Two lists on one page answer independently."""
    items = gui.add_list("Preflight", ["Fuel", "Doors", "Lights"], frozen=True, mark=mark)
    gui.add_list(None, [("Only choice", True)], frozen=True, mark=mark)
    expect(marks(leika_page)).to_have_count(4)
    expect(leika_page.locator("input[data-leika-list-entry]")).to_have_count(0)
    expect(leika_page.locator("label[data-leika-list-entry]")).to_have_count(4)
    for control in ("grip", "remove", "add"):
        expect(leika_page.locator(f"[data-leika-list-{control}]")).to_have_count(0)

    entries(leika_page).nth(1).click()
    wait_until(lambda: items.marked == ("Doors",))
    expect(marks(leika_page).nth(1)).to_be_checked()
    expect(marks(leika_page).nth(3)).to_be_checked()
    if mark == "radio":
        assert_radio_shape(marks(leika_page).nth(1))
    else:
        # Frozen is not disabled: a tick comes off the same way.
        entries(leika_page).nth(1).click()
        wait_until(lambda: items.marked == ())
