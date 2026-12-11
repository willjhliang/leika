from __future__ import annotations

import socket
import time

from playwright.sync_api import Locator, Page


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_until(predicate, timeout: float = 2.0) -> None:
    """Poll a Python-side predicate until it holds, then assert that it does."""
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert predicate()


def find_gui_row(page: Page, label: str) -> Locator:
    element = page.locator("label", has_text=label).first
    return element.locator("xpath=ancestor::*[@data-leika-gui-row][1]")


def find_gui_input(page: Page, label: str) -> Locator:
    return find_gui_row(page, label).locator("input:not([type='hidden'])").first


def box(page: Page, selector: str) -> dict[str, float]:
    value = page.locator(selector).bounding_box()
    assert value is not None, selector
    return value


def assert_dialog_on_top(dialog: Locator) -> None:
    """The open dialog receives pointer input above any surrounding overlay."""
    assert dialog.evaluate(
        """dialog => {
          const rect = dialog.getBoundingClientRect();
          return dialog.contains(document.elementFromPoint(
            rect.left + rect.width / 2,
            rect.top + rect.height / 2,
          ));
        }"""
    )


# Mouse coordinates, in CSS pixels relative to the viewport.
Point = tuple[float, float]


def center(locator: Locator) -> Point:
    """Center of a locator's bounding box, as mouse coordinates."""
    bounds = locator.bounding_box()
    assert bounds is not None, "element has no bounding box"
    return (bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2)


def drag(
    page: Page,
    start: Point,
    *waypoints: Point,
    cancel: bool = False,
    steps: int = 6,
) -> None:
    """Press at `start`, move through `waypoints` in interpolated steps, and
    release; with `cancel=True`, press Escape before releasing."""
    page.mouse.move(*start)
    page.mouse.down()
    try:
        for waypoint in waypoints:
            page.mouse.move(*waypoint, steps=steps)
        page.evaluate("() => new Promise(requestAnimationFrame)")
        if cancel:
            page.keyboard.press("Escape")
    finally:
        # A stuck press would leak into the next gesture.
        page.mouse.up()
