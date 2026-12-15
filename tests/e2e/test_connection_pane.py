"""Leika's mark, which shows the connection, and its popout;
`connectionStats.test.ts` tests the arithmetic, and test_settings.py the mark
on the phone."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Locator, expect

import leika._transport._websocket
from leika import _messages

from .utils import (
    MARK,
    RECORD_SOCKETS,
    RELEASE_FRAMES,
    box,
    mark_look,
    mark_name,
    open_leika,
    record_frames,
    recorded_frames,
    set_visibility,
    wait_until,
)

# The time, and the bloom's rotation in [0, 180) or None while it stands still.
ANGLE = """mark => {
    const transform = getComputedStyle(mark.querySelector("img")).transform;
    if (transform === "none") return [performance.now(), null];
    const matrix = new DOMMatrix(transform);
    const degrees = (Math.atan2(matrix.b, matrix.a) * 180) / Math.PI;
    return [performance.now(), ((degrees % 180) + 180) % 180];
}"""


def assert_status(mark: Locator, status: str, look: str) -> None:
    expect(mark).to_have_attribute("aria-label", mark_name(status), timeout=15_000)
    wait_until(lambda: mark_look(mark) == look)


def test_leikas_mark_shows_the_connection_and_opens_its_details(leika_server, page):
    """The mark leads the header in color while connected with its replay
    complete, turns while a connection replays or retries (pulsing
    instead under reduced motion), and grays without a connection. No state
    moves it, a turn ends on its half turn rather than snapping back, and a
    click or Enter opens the connection popout rather than a link."""
    page.emulate_media(reduced_motion="no-preference")
    page.add_init_script(RECORD_SOCKETS)
    open_leika(page, leika_server.url)
    header = page.locator("[data-leika-panel-header]")
    mark = header.locator(MARK)
    assert_status(mark, "Connected", "normal")
    assert mark.evaluate("e => e === e.parentElement.firstElementChild")
    expect(mark).to_have_role("button")
    bloom = page.evaluate("() => document.querySelector('link[rel=icon]').href")
    expect(mark.locator("img")).to_have_attribute("src", bloom)
    place = box(mark)

    popover = page.locator("[data-leika-connection-popover]")
    mark.click()
    expect(popover.get_by_text("Connection", exact=True)).to_be_visible()
    expect(mark).to_have_attribute("aria-expanded", "true")
    # Under the mark, from the header's start, once it has zoomed in.
    popover.evaluate("e => Promise.all(e.getAnimations().map((a) => a.finished))")
    assert box(popover)["x"] == pytest.approx(box(header)["x"], abs=0.5)
    page.keyboard.press("Escape")
    expect(popover).to_be_hidden()
    expect(mark).to_be_focused()
    page.keyboard.press("Enter")
    expect(popover).to_be_visible()
    page.keyboard.press("Escape")
    expect(popover).to_be_hidden()

    def replay(look: str) -> list[list]:
        """Reconnect, holding the replay until the mark shows it, and the
        mark's angle every frame until it stops."""
        page.evaluate(
            "() => { window.heldFrames = []; window.connectionTestSockets.at(-1).close(); }"
        )
        page.wait_for_function("() => window.heldFrames.length > 0", timeout=15_000)
        assert_status(mark, "Loading page", look)
        assert box(mark) == place
        record_frames(page, ANGLE, mark.element_handle())
        page.evaluate(RELEASE_FRAMES)
        assert_status(mark, "Connected", "normal")
        # A frame that samples the still mark.
        page.evaluate("() => new Promise(requestAnimationFrame)")
        return recorded_frames(page)

    frames = replay("turning")
    assert frames[0][1] is not None and frames[-1][1] is None, frames
    angles = [angle for _, angle in frames]
    # Once still it stays still, and it stops at rest on its half turn, where
    # each beat ends, rather than snapping back from mid-swing.
    stop = angles.index(None)
    assert all(angle is None for angle in angles[stop:]), frames
    last = angles[stop - 1]
    assert min(last, 180 - last) <= 2, frames

    page.emulate_media(reduced_motion="reduce")
    assert all(angle is None for _, angle in replay("pulsing"))
    page.emulate_media(reduced_motion="no-preference")

    leika_server.stop()
    assert_status(mark, "Connecting…", "turning")
    assert box(mark) == place
    set_visibility(page, "hidden")
    assert_status(mark, "Inactive", "grayed")
    assert float(mark.locator("img").evaluate("e => getComputedStyle(e).opacity")) < 1
    assert box(mark) == place
    mark.click()
    expect(popover).to_be_visible()


def test_a_click_turns_the_mark_once_and_its_popout_signs_leikas_version(leika_server, leika_page):
    """A click turns the connected mark one beat, back to still, as it opens
    the popout. The popout ends with the server's address and, under it,
    Leika's version and links, both centered; settings do not repeat them."""
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    mark = page.locator(MARK)
    assert_status(mark, "Connected", "normal")
    mark.click()
    wait_until(lambda: mark_look(mark) == "turning", timeout=1.0)
    wait_until(lambda: mark_look(mark) == "normal", timeout=3.0)

    popover = page.locator("[data-leika-connection-popover]")
    address = popover.locator("[data-leika-server-address]")
    version = popover.locator("[data-leika-version]")
    expect(address).to_contain_text("ws://")
    expect(version).to_contain_text(f"Leika v{leika.__version__}.")
    assert box(version)["y"] > box(address)["y"]
    for line in (address, version):
        expect(line).to_have_css("text-align", "center")
    page.keyboard.press("Escape")
    page.locator("[data-leika-settings-trigger]").click()
    expect(page.locator("[data-leika-settings-pane]")).to_be_visible()
    expect(page.locator("[data-leika-settings-popover]")).not_to_contain_text("Leika v")


def test_a_loading_page_shows_the_mark_connecting_not_gray(leika_page):
    """The client connects as it starts, so its mark never draws gray before
    the first connection."""
    page = leika_page
    page.add_init_script(
        """(() => {
            window.leikaMarkNames = [];
            const sample = () => {
                const mark = document.querySelector("[data-leika-connection-trigger]");
                const name = mark?.getAttribute("aria-label");
                if (name && window.leikaMarkNames.at(-1) !== name)
                    window.leikaMarkNames.push(name);
                if (!name?.startsWith("Connected;")) requestAnimationFrame(sample);
            };
            requestAnimationFrame(sample);
        })()"""
    )
    page.reload()
    expect(page.locator(MARK)).to_have_attribute(
        "aria-label", mark_name("Connected"), timeout=15_000
    )
    names = page.evaluate("() => window.leikaMarkNames")
    assert names and mark_name("Inactive") not in names, names


def test_the_popout_measures_the_connection_only_while_open_and_reports_its_loss(
    leika_server, leika_page
):
    """Pings start with the popout, which shows the round trip and what
    crossed the socket; their answers stop at the socket instead of reaching
    the message handler. A hidden tab's lost connection is inactive until it
    becomes visible."""
    pings: list[float] = []
    leika_server._websock_server.register_handler(
        _messages.ClientPingMessage, lambda client_id, message: pings.append(message.sent_ms)
    )
    warnings: list[str] = []
    leika_page.on(
        "console",
        lambda message: warnings.append(message.text) if message.type == "warning" else None,
    )
    leika_server.gui.add_slider("Weight", 0.5, min=0.0, max=1.0, step=0.1)
    mark = leika_page.locator(MARK)
    expect(mark).to_have_attribute("aria-label", mark_name("Connected"))
    leika_page.wait_for_timeout(2_500)
    assert pings == []

    mark.click()
    popover = leika_page.locator("[data-leika-connection-popover]")
    expect(popover.get_by_text("Connection", exact=True)).to_be_visible()

    def row(label: str) -> Locator:
        rows = popover.locator("[data-leika-connection-row]")
        return rows.filter(has_text=re.compile(f"^{label}"))

    expect(row("Quality")).to_contain_text(re.compile(r"Good|Fair|Poor"), timeout=10_000)
    expect(row("Latency")).to_contain_text("ms")
    assert pings
    total = re.compile(r"(\d+ bytes?|\d+(\.\d+)? [kMG]B) total\)$")
    expect(row("Received")).to_contain_text(total)
    expect(row("Sent")).to_contain_text(total)
    messages = re.compile(r"[1-9]\d* in, [1-9]\d* out")
    expect(row("Messages")).to_contain_text(messages, timeout=10_000)
    expect(row("Connected")).to_contain_text(re.compile(r"\d+s"))
    # Several ticks, so a clean console is not a race the first one won.
    leika_page.wait_for_timeout(2_500)
    assert [text for text in warnings if "unsupported" in text] == []

    set_visibility(leika_page, "hidden")
    leika_server.stop()
    expect(mark).to_have_attribute("aria-label", mark_name("Inactive"), timeout=15_000)
    expect(row("Quality")).to_have_text(re.compile("Inactive$"))


def test_a_refused_connection_names_its_reason_on_the_mark(
    leika_server, page, monkeypatch: pytest.MonkeyPatch
):
    """A server that refuses this page's protocol ends the retries; the
    mark, gray, names the reason in its tooltip and its name rather than
    reading only "Inactive". The popout's rows read in words and dashes."""
    monkeypatch.setattr(leika._transport._websocket, "protocol_fingerprint", lambda: "0" * 12)
    page.goto(leika_server.url)
    mark = page.locator(MARK)
    reason = re.compile(r"^Connection rejected: Protocol mismatch: .* Restart the server or reload")
    expect(mark).to_have_attribute(
        "aria-label", re.compile(reason.pattern + "; connection details$")
    )
    wait_until(lambda: mark_look(mark) == "grayed")
    mark.hover()
    expect(page.locator('[data-slot="tooltip-content"][data-open]')).to_have_text(reason)
    mark.click()
    popover = page.locator("[data-leika-connection-popover]")
    rows = popover.locator("[data-leika-connection-row]")
    expect(rows.filter(has_text=re.compile("^Quality"))).to_have_text(re.compile("Inactive$"))
    expect(rows.filter(has_text=re.compile("^Latency"))).to_have_text(re.compile("—$"))
    # Labels scroll their own clipped text; no native tooltip repeats it.
    expect(popover.locator("[title]")).to_have_count(0)
