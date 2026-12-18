from __future__ import annotations

import socket
import time
from pathlib import Path

import pytest
from playwright.sync_api import CDPSession, ElementHandle, Locator, Page, expect

CLIP = Path(__file__).parent / "assets" / "video.mp4"
READY = '[data-viewport-workspace][aria-busy="false"]'
VIDEOS = "[...document.querySelectorAll('video')]"
# Leika's mark, which leads the panel header, shows the connection in its
# look and name, and opens the connection popout.
MARK = "[data-leika-connection-trigger]"
# Playwright's WebKit plays media through GStreamer, which gives a paused
# video it seeked only its current frame (HAVE_CURRENT_DATA), however long it
# waits. A clock that waits for its videos to have data to play on before
# playing them never starts there.
GSTREAMER_PAUSED_SEEK = "Playwright's WebKit buffers no further data for a paused, seeked video"
# An init script: a WebSocket that never opens, so the page shows only what
# it was served.
NO_SOCKET = """window.WebSocket = class {
    static CONNECTING = 0;
    static OPEN = 1;
    readyState = 0;
    close() {}
};"""


# Record every socket the page opens, so a test can close one directly, and
# hold the frames the page receives while `window.heldFrames` is a list.
RECORD_SOCKETS = """(() => {
    const BrowserWebSocket = window.WebSocket;
    window.connectionTestSockets = [];
    window.WebSocket = class extends BrowserWebSocket {
        constructor(...args) {
            super(...args);
            window.connectionTestSockets.push(this);
        }
        get onmessage() {
            return super.onmessage;
        }
        set onmessage(handler) {
            super.onmessage = (event) => {
                if (window.heldFrames) window.heldFrames.push(() => handler(event));
                else handler(event);
            };
        }
    };
})();"""
RELEASE_FRAMES = (
    "() => { const held = window.heldFrames; window.heldFrames = null;"
    " held.forEach((receive) => receive()); }"
)


def mark_name(status: str) -> str:
    """Leika's mark's accessible name while it shows `status`."""
    return f"{status}; connection details"


def shortcut(page: Page, key: str) -> str:
    """How the shell writes Cmd/Ctrl+`key`: as a Mac's where the browser says
    it runs on one, as Playwright's WebKit does on any system."""
    mac = page.evaluate("/Mac|iPhone|iPad|iPod/.test(navigator.userAgent)")
    return f"⌘{key}" if mac else f"Ctrl+{key}"


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def open_leika(page: Page, url: str) -> Page:
    """Load a Leika page and wait until its workspace is connected and ready."""
    page.goto(url)
    page.wait_for_selector(READY, timeout=15_000)
    return page


def serve_scene(page: Page, url: str) -> str:
    """Answer `page`'s requests for `url` with a page a frame may hold, a
    stand-in for a Viser scene whose window can carry a marker, and return
    `url`. Leika's own pages refuse to be framed, and Firefox runs no script
    in a refused frame, so evaluating there never returns."""
    page.route(
        url,
        lambda route: route.fulfill(
            content_type="text/html", body="<!doctype html><title>Scene</title>"
        ),
    )
    return url


def wait_until(predicate, timeout: float = 5.0) -> None:
    """Poll a Python-side predicate until it holds, then assert that it does;
    by default as long as Playwright's own expectations wait."""
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert predicate()


def focus_from_keyboard(locator: Locator) -> None:
    """Focus `locator` as keyboard focus, which shows its ring: every browser
    takes a script's focus for the keyboard's once a key last moved focus,
    and only Chromium after any key press."""
    locator.page.keyboard.press("Tab")
    locator.focus()


def wait_for_scheme(page: Page, scheme: str) -> None:
    page.wait_for_function(
        "dark => document.documentElement.classList.contains('dark') === dark",
        arg=scheme == "dark",
        timeout=10_000,
    )


def set_visibility(page: Page, visibility: str) -> None:
    """Set the document's visibility and announce it: headless browsers do not
    reliably hide a page brought behind another."""
    page.evaluate(
        """visibility => {
            Object.defineProperty(document, "visibilityState", {
                configurable: true,
                value: visibility,
            });
            document.dispatchEvent(new Event("visibilitychange"));
        }""",
        visibility,
    )


def slow_transitions(page: Page, selector: str, duration: str = "3s") -> ElementHandle:
    """Slow every transition and animation on `selector` to `duration`, until
    the returned style element is removed."""
    return page.add_style_tag(
        content=f"{selector} {{ transition-duration: {duration} !important;"
        f" animation-duration: {duration} !important; }}"
    )


def record_frames(page: Page, sample: str, arg: object = None) -> None:
    """Collect the JS function `sample(arg)`'s result on every animation frame,
    until `recorded_frames` returns them."""
    page.evaluate(
        f"""arg => {{
          const sample = {sample};
          const frames = (window.__leikaFrames = []);
          const tick = () => {{
            if (window.__leikaFrames !== frames) return;
            frames.push(sample(arg));
            requestAnimationFrame(tick);
          }};
          requestAnimationFrame(tick);
        }}""",
        arg,
    )
    page.wait_for_function("() => window.__leikaFrames.length > 0")


def recorded_frames(page: Page) -> list:
    return page.evaluate("() => [window.__leikaFrames, (window.__leikaFrames = null)][0]")


def find_gui_row(page: Page, label: str) -> Locator:
    element = page.locator("label", has_text=label).first
    return element.locator("xpath=ancestor::*[@data-leika-gui-row][1]")


def find_gui_input(page: Page, label: str) -> Locator:
    return find_gui_row(page, label).locator("input:not([type='hidden'])").first


def box(locator: Locator) -> dict[str, float]:
    value = locator.bounding_box()
    assert value is not None, locator
    return value


def settle_animations(locator: Locator) -> None:
    """Wait two frames, for animations about to start, then until the element
    runs none. A canceled animation, whose ``finished`` rejects, ends the wait
    as a finished one does."""
    locator.evaluate(
        """async element => {
            await new Promise(requestAnimationFrame);
            await new Promise(requestAnimationFrame);
            let running;
            while ((running = element.getAnimations().filter(a => a.playState === "running")).length) {
                await Promise.allSettled(running.map(a => a.finished));
            }
        }"""
    )


def peek_docked_panel(page: Page, side: str | None = None) -> Locator:
    """Rest the pointer 24px in from one side of the window, by default the
    collapsed docked panel's own, until the panel peeks over the canvas from
    there, and return the panel."""
    panel = page.get_by_test_id("control-panel")
    size = page.viewport_size
    assert size is not None
    side = side or panel.get_attribute("data-leika-placement")
    page.mouse.move(24.0 if side == "left" else size["width"] - 24.0, size["height"] / 2)
    expect(panel).to_have_attribute("data-leika-peek", side)
    return panel


def expand_docked_panel(page: Page, side: str | None = None) -> None:
    """Bring a collapsed docked panel back as a mouse does: peek it from a
    side, by default its own, then click its header, which docks it there."""
    panel = peek_docked_panel(page, side)
    side = panel.get_attribute("data-leika-peek")
    panel.locator("[data-leika-panel-drag-space]").click()
    expect(panel).not_to_have_attribute("data-leika-collapsed", "true")
    expect(panel).to_have_attribute("data-leika-placement", side)


def mark_look(mark: Locator) -> str:
    """How Leika's mark draws its bloom: "turning", "pulsing" (the turn under
    reduced motion), "grayed" or "normal"."""
    return mark.locator("img").evaluate(
        """img => {
            const style = getComputedStyle(img);
            if (style.animationName.includes("turn")) return "turning";
            if (style.animationName.includes("pulse")) return "pulsing";
            if (style.animationName !== "none") return style.animationName;
            return style.filter.includes("grayscale") ? "grayed" : "normal";
        }"""
    )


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
    bounds = box(locator)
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


def require_webgl(page: Page) -> None:
    """Skip the test where the browser has no WebGL, which Viser draws its
    scene with: headless Firefox has none."""
    if not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"):
        pytest.skip("draws a Viser scene, which needs WebGL, which this browser lacks")


def touch_session(page: Page) -> CDPSession:
    """A CDP session to touch `page` through, for a finger that holds or
    moves: Playwright's touchscreen only taps. Only Chromium speaks CDP, so
    elsewhere the test skips."""
    browser = page.context.browser
    if browser is None or browser.browser_type.name != "chromium":
        pytest.skip("holds or drags a finger through CDP touch emulation, only in Chromium")
    return page.context.new_cdp_session(page)


def touch_drag(page: Page, start: Point, end: Point, steps: int = 8) -> None:
    """Drag one finger from `start` to `end`, a frame per step."""
    cdp = touch_session(page)
    try:
        cdp.send(
            "Input.dispatchTouchEvent",
            {"type": "touchStart", "touchPoints": [dict(zip("xy", start))]},
        )
        for step in range(1, steps + 1):
            point = [a + (b - a) * step / steps for a, b in zip(start, end)]
            cdp.send(
                "Input.dispatchTouchEvent",
                {"type": "touchMove", "touchPoints": [dict(zip("xy", point))]},
            )
            page.evaluate("() => new Promise(requestAnimationFrame)")
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    finally:
        cdp.detach()
