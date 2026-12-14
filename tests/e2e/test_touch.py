"""Touch screens, after Material and Apple: a long press shows a control's hint,
and a cut-off label in full, in Leika's tooltip; the phone sheet follows a
finger on its header and settles by where and how fast it was let go."""

from __future__ import annotations

import time
from collections.abc import Generator

import numpy as np
import pytest
from playwright.sync_api import Page, expect

import leika

from .utils import (
    Point,
    box,
    center,
    drag,
    find_gui_input,
    open_leika,
    shortcut,
    slow_transitions,
    touch_session,
)

TOOLTIP = '[data-slot="tooltip-content"][data-open]'
LONG_LABEL = "Shadows from every light source in the scene"


class Finger:
    """One finger on a touch screen. Each move waits a frame, as a real
    finger's would."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.cdp = touch_session(page)

    def _send(self, kind: str, point: Point | None = None) -> None:
        points = [] if point is None else [{"x": point[0], "y": point[1]}]
        self.cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    def down(self, point: Point) -> None:
        self._send("touchStart", point)
        self.page.evaluate("() => new Promise(requestAnimationFrame)")

    def move(self, point: Point) -> None:
        self._send("touchMove", point)
        self.page.evaluate("() => new Promise(requestAnimationFrame)")

    def up(self) -> None:
        self._send("touchEnd")

    def hold(self, point: Point, ms: int = 700) -> None:
        self.down(point)
        self.page.wait_for_timeout(ms)

    def slide(self, start: Point, dy: float, steps: int = 10, rest_ms: int = 150) -> None:
        """Press, move `dy` down in `steps` frames, and rest before lifting:
        long enough, and the release carries no speed."""
        self.down(start)
        for step in range(1, steps + 1):
            self.move((start[0], start[1] + dy * step / steps))
        if rest_ms:
            self.page.wait_for_timeout(rest_ms)
        self.up()


@pytest.fixture()
def open_phone(page: Page, page_errors: list[str]) -> Generator:
    """Open a page on a 390x844 touch screen; its uncaught errors fail the
    test, as the default page's do."""
    contexts = []

    def make(url: str, reduced_motion: str = "reduce") -> Page:
        context = page.context.browser.new_context(  # type: ignore[union-attr]
            viewport={"width": 390, "height": 844},
            has_touch=True,
            is_mobile=True,
            device_scale_factor=1,
            reduced_motion=reduced_motion,  # type: ignore[arg-type]
        )
        contexts.append(context)
        phone = context.new_page()
        phone.on("pageerror", lambda error: page_errors.append(str(error)))
        return open_leika(phone, url)

    yield make
    for context in contexts:
        context.close()


def label_point(page: Page, text: str) -> Point:
    return center(page.locator("label", has_text=text).first)


def test_a_long_press_on_a_label_shows_its_hint_and_presses_nothing(
    leika_server: leika.Server, open_phone
):
    """Material's touch tooltip: held still about half a second, a row's label
    shows the row's hint, which stays a moment after the finger lifts or until
    the next tap. The press neither selects, calls up a menu, nor reaches the
    control the label names; a tap still does."""
    gui = leika_server.gui
    shadows = gui.add_checkbox("Shadows", True, hint="Casts soft shadows.")
    gui.add_checkbox("Plain", True)
    phone = open_phone(leika_server.url)
    finger = Finger(phone)
    phone.evaluate(
        """() => { window.__menus = 0;
          addEventListener("contextmenu", e => { if (!e.defaultPrevented) window.__menus++; });
          addEventListener("selectstart", () => window.__menus++); }"""
    )
    tooltip = phone.locator(TOOLTIP)

    finger.hold(label_point(phone, "Shadows"))
    expect(tooltip).to_have_text("Casts soft shadows.")
    finger.up()
    phone.wait_for_timeout(1000)
    expect(tooltip).to_be_visible()
    assert shadows.value is True
    expect(tooltip).to_be_hidden(timeout=1500)
    assert phone.evaluate("window.__menus") == 0

    # The next tap closes it at once, and a tap on the label works as before.
    finger.hold(label_point(phone, "Shadows"))
    finger.up()
    expect(tooltip).to_be_visible()
    phone.touchscreen.tap(*label_point(phone, "Plain"))
    expect(tooltip).to_be_hidden(timeout=500)
    expect(phone.get_by_role("checkbox", name="Plain", exact=True)).not_to_be_checked()
    phone.touchscreen.tap(*label_point(phone, "Shadows"))
    expect(phone.get_by_role("checkbox", name="Shadows", exact=True)).not_to_be_checked()
    phone.wait_for_timeout(700)
    expect(tooltip).to_have_count(0)

    # A label with nothing to add shows nothing, and a finger that moves is
    # a scroll, not a press.
    finger.hold(label_point(phone, "Plain"))
    finger.up()
    expect(tooltip).to_have_count(0)
    start = label_point(phone, "Shadows")
    finger.down(start)
    finger.move((start[0], start[1] - 30))
    phone.wait_for_timeout(700)
    finger.up()
    expect(tooltip).to_have_count(0)


def test_a_long_press_shows_a_cut_off_label_in_full_above_its_hint(
    leika_server: leika.Server, open_phone
):
    gui = leika_server.gui
    gui.add_checkbox(LONG_LABEL, True, hint="Slower on large scenes.")
    gui.add_text("Output directory for rendered frames", "/tmp/frames")
    gui.add_text("Name", "Ada", hint="Shown in the title.")
    phone = open_phone(leika_server.url)
    finger = Finger(phone)
    tooltip = phone.locator(TOOLTIP)

    finger.hold(label_point(phone, "Shadows from"))
    expect(tooltip).to_have_text(f"{LONG_LABEL}Slower on large scenes.")
    # The label stays put under the finger rather than scrolling there.
    assert phone.locator("[data-leika-hover-scroll-active]").count() == 0
    finger.up()
    expect(phone.get_by_role("checkbox", name=LONG_LABEL, exact=True)).to_be_checked()
    phone.touchscreen.tap(5, 5)
    expect(tooltip).to_have_count(0)

    # Without a hint, the label alone; a label shown whole adds nothing.
    finger.hold(label_point(phone, "Output directory"))
    expect(tooltip).to_have_text("Output directory for rendered frames")
    finger.up()
    expect(find_gui_input(phone, "Output directory")).not_to_be_focused()
    phone.touchscreen.tap(5, 5)
    finger.hold(label_point(phone, "Name"))
    expect(tooltip).to_have_text("Shown in the title.")
    finger.up()


def test_a_long_press_on_an_icon_button_shows_its_hint_without_pressing_it(
    leika_server: leika.Server, open_phone
):
    leika_server.gui.add_checkbox("Enabled", True)
    leika_server.panes.add_image(np.zeros((8, 8, 3), np.uint8), pane_id="image", title="Image")
    phone = open_phone(leika_server.url)
    finger = Finger(phone)
    tooltip = phone.locator(TOOLTIP)
    gear = phone.locator("[data-leika-settings-trigger]")
    zoom = phone.locator('[data-viewport-pane-zoom="image"]')

    finger.hold(center(gear))
    expect(tooltip).to_have_text("Settings")
    finger.up()
    phone.wait_for_timeout(300)
    expect(phone.locator("[data-leika-settings-popover]")).to_have_count(0)
    expect(gear).to_have_attribute("aria-expanded", "false")

    finger.hold(center(zoom))
    expect(tooltip).to_have_text(f"Zoom ({shortcut(phone, 'E')})")
    finger.up()
    phone.wait_for_timeout(300)
    expect(zoom).to_have_attribute("aria-pressed", "false")

    # A tap presses as before, with no tooltip.
    phone.touchscreen.tap(*center(zoom))
    expect(zoom).to_have_attribute("aria-pressed", "true")


def test_a_mouse_on_a_cut_off_label_reads_its_hint_as_the_label_scrolls(gui, leika_page):
    """A mouse hovering the label finds the tooltip a long press shows while
    the label scrolls, its right-click menu is the browser's, and a press on
    it is a click at once. A cut-off label without a hint scrolls alone."""
    page = leika_page
    shadows = gui.add_checkbox(LONG_LABEL, True, hint="Slower on large scenes.")
    gui.add_text("Output directory for rendered frames", "/tmp/frames")
    page.locator("label", has_text="Output directory").hover()
    page.wait_for_timeout(900)
    expect(page.locator(TOOLTIP)).to_have_count(0)
    label = page.locator("label", has_text="Shadows from").first
    label.hover()
    expect(page.locator(TOOLTIP)).to_have_text(f"{LONG_LABEL}Slower on large scenes.")
    expect(label.locator("[data-leika-hover-scroll-active]")).to_have_count(1)
    prevented = label.evaluate(
        """label => {
          const event = new PointerEvent("contextmenu", {bubbles: true, cancelable: true, pointerType: "mouse"});
          label.dispatchEvent(event);
          return event.defaultPrevented;
        }"""
    )
    assert prevented is False
    page.mouse.down()
    page.wait_for_timeout(700)
    page.mouse.up()
    page.wait_for_timeout(200)
    assert shadows.value is False


# The phone sheet. Its header is 48px tall in Comfortable; open, the sheet is
# 60% of the window.
HEIGHT = 844
OPEN_TOP = HEIGHT - 0.6 * HEIGHT


def sheet_top(page: Page) -> float:
    return page.evaluate(
        "() => document.querySelector('[data-leika-bottom-panel]').getBoundingClientRect().top"
    )


def folded_top(page: Page) -> float:
    header = page.locator("[data-leika-bottom-panel] [data-leika-panel-header]").locator("..")
    return HEIGHT - box(header)["height"]


def grip(page: Page) -> Point:
    return center(page.locator("[data-leika-bottom-panel] [data-leika-panel-drag-space]"))


def settled(page: Page) -> float:
    """The sheet's top once it stops moving."""
    previous = None
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        top = sheet_top(page)
        if previous is not None and abs(top - previous) < 0.01:
            return top
        previous = top
        page.wait_for_timeout(100)
    raise AssertionError("the sheet kept moving")


@pytest.fixture()
def sheet_server(leika_server: leika.Server) -> leika.Server:
    for index in range(30):
        leika_server.gui.add_checkbox(f"Row {index + 1}", True)
    return leika_server


def test_the_phone_sheet_follows_a_finger_on_its_header_with_its_toasts(
    sheet_server: leika.Server, open_phone
):
    phone = open_phone(sheet_server.url, reduced_motion="no-preference")
    finger = Finger(phone)
    handle = phone.locator("[data-leika-bottom-panel-handle]")
    sheet_server.gui.add_notification("Export finished", auto_close_seconds=None)
    toast = phone.locator('[data-slot="toast"]')
    expect(toast).to_be_visible()
    assert settled(phone) == pytest.approx(OPEN_TOP, abs=0.5)
    phone.wait_for_timeout(600)
    gap = sheet_top(phone) - box(toast)["y"] - box(toast)["height"]
    assert gap > 0

    # 1:1 under the finger, from where it was grabbed, with the toast riding
    # on its top edge.
    start = grip(phone)
    finger.down(start)
    for step in range(1, 11):
        finger.move((start[0], start[1] + 12 * step))
    assert sheet_top(phone) == pytest.approx(OPEN_TOP + 120, abs=1)
    toast_bottom = box(toast)["y"] + box(toast)["height"]
    assert sheet_top(phone) - toast_bottom == pytest.approx(gap, abs=1)
    # Let go short of halfway, and slowly: it returns open.
    phone.wait_for_timeout(150)
    finger.up()
    assert settled(phone) == pytest.approx(OPEN_TOP, abs=0.5)
    expect(handle).to_have_attribute("aria-expanded", "true")

    # Past halfway it folds to its header, the toast with it.
    finger.slide(grip(phone), 300)
    assert settled(phone) == pytest.approx(folded_top(phone), abs=0.5)
    expect(handle).to_have_attribute("aria-expanded", "false")
    expect(phone.locator("[data-leika-bottom-panel] [data-leika-panel-body]")).to_be_hidden()
    toast_bottom = box(toast)["y"] + box(toast)["height"]
    assert sheet_top(phone) - toast_bottom == pytest.approx(gap, abs=1)

    # A short, quick flick up opens it; the same distance slowly does not.
    finger.slide(grip(phone), -80, steps=4)
    assert settled(phone) == pytest.approx(folded_top(phone), abs=0.5)
    finger.slide(grip(phone), -80, steps=4, rest_ms=0)
    assert settled(phone) == pytest.approx(OPEN_TOP, abs=0.5)
    expect(handle).to_have_attribute("aria-expanded", "true")
    expect(phone.get_by_text("Row 1", exact=True)).to_be_visible()

    # Past its ends it gives, less the farther it goes, and springs back.
    start = grip(phone)
    finger.down(start)
    for step in range(1, 11):
        finger.move((start[0], start[1] - 15 * step))
    stretched = OPEN_TOP - sheet_top(phone)
    assert 10 < stretched < 100
    finger.up()
    assert settled(phone) == pytest.approx(OPEN_TOP, abs=0.5)

    # A tap on the header folds and unfolds it.
    phone.touchscreen.tap(*grip(phone))
    assert settled(phone) == pytest.approx(folded_top(phone), abs=0.5)
    phone.touchscreen.tap(*grip(phone))
    assert settled(phone) == pytest.approx(OPEN_TOP, abs=0.5)


def test_the_phone_sheet_can_be_caught_while_it_settles(sheet_server: leika.Server, open_phone):
    phone = open_phone(sheet_server.url, reduced_motion="no-preference")
    # Slowed, so the catch lands mid-way however busy the machine is.
    slow_transitions(phone, "[data-leika-bottom-panel]")
    finger = Finger(phone)
    handle = phone.locator("[data-leika-bottom-panel-handle]")
    phone.touchscreen.tap(*center(handle))
    phone.wait_for_timeout(300)
    start = grip(phone)
    finger.down(start)
    caught = sheet_top(phone)
    assert OPEN_TOP + 5 < caught < folded_top(phone) - 5
    phone.wait_for_timeout(200)
    assert sheet_top(phone) == pytest.approx(caught, abs=0.5)
    # Carried back up from there, it follows the finger.
    for step in range(1, 6):
        finger.move((start[0], start[1] - 10 * step))
    assert sheet_top(phone) == pytest.approx(caught - 50, abs=1)
    phone.wait_for_timeout(150)
    finger.up()
    assert settled(phone) in (
        pytest.approx(OPEN_TOP, abs=0.5),
        pytest.approx(folded_top(phone), abs=0.5),
    )


def test_a_restored_fold_places_the_phone_sheet_at_once(sheet_server: leika.Server, open_phone):
    """The sheet slides only as the viewer folds it: reopened folded, it
    takes its place without sliding there."""
    phone = open_phone(sheet_server.url, reduced_motion="no-preference")
    handle = phone.locator("[data-leika-bottom-panel-handle]")
    phone.touchscreen.tap(*grip(phone))
    folded = settled(phone)
    assert folded == pytest.approx(folded_top(phone), abs=0.5)
    phone.add_init_script(
        """
        window.leikaSheetTops = [];
        const record = () => {
          const sheet = document.querySelector('[data-leika-bottom-panel]');
          if (sheet) window.leikaSheetTops.push(sheet.getBoundingClientRect().top);
          if (window.leikaSheetTops.length < 60) requestAnimationFrame(record);
        };
        requestAnimationFrame(record);
        """
    )
    phone.reload()
    expect(handle).to_have_attribute("aria-expanded", "false")
    phone.wait_for_function("() => window.leikaSheetTops.length >= 60")
    tops = phone.evaluate("window.leikaSheetTops")
    assert tops[-1] == pytest.approx(folded, abs=0.5)
    between = [top for top in tops if OPEN_TOP + 1 < top < folded - 1]
    assert between == [], tops


def test_under_reduced_motion_the_phone_sheet_settles_at_once(
    sheet_server: leika.Server, open_phone
):
    """Tracking the finger is the viewer's own motion, so it stays; the
    settle after it does not animate."""
    phone = open_phone(sheet_server.url)
    finger = Finger(phone)
    start = grip(phone)
    finger.down(start)
    for step in range(1, 11):
        finger.move((start[0], start[1] + 30 * step))
    assert sheet_top(phone) == pytest.approx(OPEN_TOP + 300, abs=1)
    phone.wait_for_timeout(150)
    finger.up()
    phone.evaluate("() => new Promise(requestAnimationFrame)")
    assert sheet_top(phone) == pytest.approx(folded_top(phone), abs=0.5)


def test_a_mouse_leaves_the_phone_sheet_header_to_its_buttons(
    leika_server: leika.Server, page: Page
):
    """In a window as narrow as a phone's, a mouse folds the sheet with its
    button alone, as before: a click or drag on the header moves nothing."""
    leika_server.gui.add_checkbox("Enabled", True)
    page.set_viewport_size({"width": 420, "height": 700})
    open_leika(page, leika_server.url)
    handle = page.locator("[data-leika-bottom-panel-handle]")
    space = page.locator("[data-leika-bottom-panel] [data-leika-panel-drag-space]")
    top = sheet_top(page)
    space.click()
    x, y = center(space)
    drag(page, (x, y), (x, y + 200))
    page.wait_for_timeout(200)
    expect(handle).to_have_attribute("aria-expanded", "true")
    assert sheet_top(page) == top
    handle.click()
    expect(handle).to_have_attribute("aria-expanded", "false")
