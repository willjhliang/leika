"""Lists marked as a checklist or radio choice, from the click to what Python
reads. ``Checklist.test.ts`` pins what is drawn for a value and ``test_gui.py``
what the handle makes of one; these cover the pair travelling between them."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import box, center, drag, wait_until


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


def test_a_tick_is_reported_with_the_words_it_is_against(leika_server, leika_page):
    items = leika_server.gui.add_list(
        "Preflight", ["Fuel", ("Doors", True), "Lights"], mark="check"
    )
    boxes = marks(leika_page)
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


def test_selecting_one_radio_clears_the_previous_selection(leika_server, leika_page):
    choices = leika_server.gui.add_list(
        "Density", ["Default", ("Comfortable", True), "Compact"], mark="radio"
    )
    radios = marks(leika_page)
    expect(radios).to_have_count(3)
    expect(radios.nth(1)).to_be_checked()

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


@pytest.mark.parametrize("mark", ["check", "radio"])
def test_a_mark_travels_with_its_entry(mark, leika_server, leika_page):
    """A row carries an answer, so a reorder moves the pair; ticks left at
    their row numbers would answer a different question."""
    items = leika_server.gui.add_list(
        "Tasks", [("Write", True), ("Review", False), ("Ship", False)], mark=mark
    )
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


def test_an_empty_checklist_is_filled_a_pair_at_a_time(leika_server, leika_page):
    """With no item to copy the shape from, the browser's entries must still
    be read as pairs."""
    items = leika_server.gui.add_list("Tasks", mark="check")
    leika_page.locator("[data-leika-list-add]").click()
    wait_until(lambda: items.value == (("", False),))
    assert all(isinstance(item, tuple) for item in items.value)
    entries(leika_page).first.fill("Write the draft")
    marks(leika_page).first.click()
    wait_until(lambda: items.marked == ("Write the draft",))


def test_no_box_is_caught_half_filled_when_an_entry_lands(leika_server, leika_page):
    """Rows are keyed by place, so a reorder rewrites what each holds; a box
    easing between colours would show one item's tick on another. The two
    "Write" entries rule out keying rows by their words instead."""
    items = leika_server.gui.add_list(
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
    leika_page.evaluate(
        """() => {
            window.__leikaHalfFilled = 0;
            window.__leikaWatching = true;
            const midway = (paint) => {
              const alpha = paint.match(/\\/\\s*([0-9.]+)\\s*\\)/);
              return alpha !== null && Number(alpha[1]) > 0.01 && Number(alpha[1]) < 0.99;
            };
            const tick = () => {
              for (const box of document.querySelectorAll("[data-leika-list-mark]")) {
                if (midway(getComputedStyle(box).backgroundColor)) window.__leikaHalfFilled += 1;
              }
              if (window.__leikaWatching) requestAnimationFrame(tick);
            };
            requestAnimationFrame(tick);
        }"""
    )
    leika_page.mouse.up()
    wait_until(lambda: items.value == (("Write", False), ("Ship", False), ("Write", True)))
    leika_page.wait_for_timeout(600)
    half_filled = leika_page.evaluate(
        "() => { window.__leikaWatching = false; return window.__leikaHalfFilled; }"
    )
    assert half_filled == 0, f"{half_filled} frames of a half-filled box"
    expect(marks(leika_page).nth(2)).to_be_checked()
    expect(marks(leika_page).nth(0)).not_to_be_checked()


def test_editing_arrows_keep_the_caret_and_radio_arrows_select(leika_server, leika_page):
    choices = leika_server.gui.add_list(
        "Density", [("Default", True), "Comfortable", "Compact"], mark="radio"
    )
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


def test_same_turn_drag_release_commits_the_latest_pointer_position(leika_server, leika_page):
    """The whole gesture is dispatched in one turn, before React can render a
    move, so the release must read the event's pointer rather than a closure
    from the last render."""
    choices = leika_server.gui.add_list(
        "Density", [("Default", True), "Comfortable", "Compact"], mark="radio"
    )
    rows = leika_page.locator("[data-leika-list-item]")
    expect(rows).to_have_count(3)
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
def test_a_frozen_list_is_answered_by_clicking_its_words(mark, leika_server, leika_page):
    """Frozen fixes the words, number and order: the entries are plain labels,
    which are a larger target than the mark itself, and no list controls are
    drawn. Two lists on one page answer independently."""
    items = leika_server.gui.add_list(
        "Preflight", ["Fuel", "Doors", "Lights"], frozen=True, mark=mark
    )
    leika_server.gui.add_list(None, [("Only choice", True)], frozen=True, mark=mark)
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
