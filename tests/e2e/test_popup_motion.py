"""How popups, dialogs, tooltips and folders move.

They move by transitions on Base UI's starting and ending styles rather than
keyframes, so one closed or reversed mid-way turns back from where it is;
under reduced motion they only fade. The conftest forces reduced motion, so
tests about movement allow it themselves, and each slows the transitions it
watches so that a slow runner still sees the motion mid-way."""

from __future__ import annotations

from playwright.sync_api import Locator, Page, expect

from .utils import find_gui_row, record_frames, recorded_frames, slow_transitions

POPOVER = '[data-slot="popover-content"]'
DIALOG = '[data-slot="dialog-content"]'
FOLDER = '[data-leika-section] [data-slot="accordion-content"]'
TOOLTIP = '[data-slot="tooltip-content"]'


def wait_mid_way(page: Page, selector: str, low: float = 0.2, high: float = 0.8) -> None:
    """Wait until `selector`'s opacity is mid-way through a fade."""
    page.wait_for_function(
        """([selector, low, high]) => {
            const el = document.querySelector(selector);
            const value = el && Number(getComputedStyle(el).opacity);
            return el !== null && value > low && value < high;
        }""",
        arg=[selector, low, high],
    )


def escape_mid_way(page: Page, selector: str) -> tuple[float, list[float]]:
    """Press Escape mid-way through `selector`'s entrance. Return the opacity
    its entrance had reached when its exit began, since the entrance goes on
    until the browser handles the key: the last two entrance frames' opacity,
    carried on at their pace to the exit's first frame, however far apart a
    loaded browser paints them. Also return the opacity on each exit frame."""
    wait_mid_way(page, selector)
    record_frames(
        page,
        """s => { const el = document.querySelector(s);
          return el && [Number(getComputedStyle(el).opacity), el.hasAttribute("data-ending-style"),
                        performance.now()]; }""",
        selector,
    )
    page.wait_for_function("() => window.__leikaFrames.filter(Boolean).length > 1")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    frames = [frame for frame in recorded_frames(page) if frame is not None]
    start = next(index for index, (_, ending, _) in enumerate(frames) if ending)
    (before, _, then), (last, _, now) = frames[start - 2 : start]
    reached = last + (last - before) / (now - then) * (frames[start][2] - now)
    return reached, [opacity for opacity, _, _ in frames[start:]]


def add_popup_folder(gui, page: Page) -> Locator:
    """A popup folder, and the button that opens it."""
    with gui.add_folder("Options", popup=True):
        gui.add_checkbox("Inside", initial_value=True)
    return find_gui_row(page, "Options").get_by_role("button")


def test_a_popover_closed_mid_entrance_fades_back_from_where_it_is(gui, leika_page):
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    trigger = add_popup_folder(gui, page)
    slow_transitions(page, POPOVER)
    trigger.click()
    reached, frames = escape_mid_way(page, POPOVER)
    # Keyframes would restart the exit from fully open.
    assert max(frames) <= reached + 0.05, (reached, frames)
    assert frames[-1] < reached, (reached, frames)


def test_a_modal_dismissed_mid_entrance_fades_back_from_where_it_is(gui, leika_page):
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    slow_transitions(page, DIALOG)
    with gui.add_modal("Details"):
        gui.add_checkbox("Inside", initial_value=True)
    reached, frames = escape_mid_way(page, DIALOG)
    assert max(frames) <= reached + 0.05, (reached, frames)
    assert frames[-1] < reached, (reached, frames)


def test_under_reduced_motion_popups_and_dialogs_only_fade(gui, leika_page):
    page = leika_page
    trigger = add_popup_folder(gui, page)
    slow_transitions(page, f"{POPOVER}, {DIALOG}")

    def movement(selector: str) -> dict:
        wait_mid_way(page, selector)
        return page.locator(selector).evaluate(
            "el => { const s = getComputedStyle(el); return {scale: s.scale, transform: s.transform}; }"
        )

    trigger.click()
    assert movement(POPOVER) == {"scale": "none", "transform": "none"}
    page.keyboard.press("Escape")
    expect(page.locator(POPOVER)).to_be_hidden(timeout=10_000)

    with gui.add_modal("Details"):
        gui.add_checkbox("Inside", initial_value=True)
    assert movement(DIALOG) == {"scale": "none", "transform": "none"}
    page.keyboard.press("Escape")
    expect(page.locator(DIALOG)).to_have_count(0, timeout=10_000)

    # Allowed motion grows and slides them in.
    page.emulate_media(reduced_motion="no-preference")
    trigger.click()
    grown = movement(POPOVER)
    assert grown["scale"] != "none", grown


def test_a_follow_up_hint_opens_and_the_last_one_closes_at_once(gui, leika_page):
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    gui.add_checkbox("First", initial_value=True, hint="First hint")
    gui.add_checkbox("Second", initial_value=False, hint="Second hint")
    slow_transitions(page, TOOLTIP)
    tips = page.locator(TOOLTIP)
    find_gui_row(page, "First").locator("label").hover()
    expect(tips).to_have_text(["First hint"])
    find_gui_row(page, "Second").locator("label").hover()
    expect(tips).to_have_text(["Second hint"], timeout=1_000)
    state = tips.evaluate(
        "tip => [tip.dataset.instant, tip.getAnimations().length, getComputedStyle(tip).opacity]"
    )
    assert state == ["delay", 0, "1"], state


def test_a_folder_reversed_mid_way_turns_back_and_reduced_motion_snaps(gui, leika_page):
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    with gui.add_folder("Section"):
        for index in range(4):
            gui.add_checkbox(f"Row {index}", initial_value=True)
    trigger = page.get_by_role("button", name="Section")
    contents = page.locator(FOLDER)
    expect(contents).to_be_visible()
    full = contents.evaluate("el => el.getBoundingClientRect().height")
    slow_transitions(page, FOLDER)

    trigger.click()
    page.wait_for_function(
        """([selector, full]) => {
            const el = document.querySelector(selector);
            const height = el && el.getBoundingClientRect().height;
            return el !== null && height > full * 0.2 && height < full * 0.8;
        }""",
        arg=[FOLDER, full],
    )
    record_frames(
        page,
        "s => { const el = document.querySelector(s); return el ? el.getBoundingClientRect().height : 0; }",
        FOLDER,
    )
    # Its height when the second click arrives, since it closes on until then.
    trigger.evaluate(
        """(trigger, s) => trigger.addEventListener("click", () => {
            window.reversedAt = document.querySelector(s).getBoundingClientRect().height;
        }, {capture: true, once: true})""",
        FOLDER,
    )
    trigger.click()
    page.wait_for_timeout(500)
    heights = recorded_frames(page)
    reached = page.evaluate("window.reversedAt")
    # It turns back from there; keyframes would snap shut and grow again
    # from nothing.
    assert min(heights) > reached / 2, (reached, heights)
    assert heights[-1] > min(heights), (reached, heights)

    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function(
        "([s, full]) => document.querySelector(s).getBoundingClientRect().height >= full - 1",
        arg=[FOLDER, full],
        timeout=10_000,
    )
    trigger.click()
    expect(contents).to_be_hidden(timeout=1_000)
    trigger.click()
    expect(contents).to_be_visible(timeout=1_000)
    assert contents.evaluate("el => el.getBoundingClientRect().height") >= full - 1
