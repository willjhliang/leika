"""The connection badge and its popout; `connectionStats.test.ts` tests the
arithmetic."""

from __future__ import annotations

import re

from playwright.sync_api import Locator, Page, expect

from leika import _messages

TRIGGER = "[data-leika-connection-trigger]"


def open_connection(page: Page) -> Locator:
    page.locator(TRIGGER).click()
    popover = page.locator("[data-leika-connection-popover]")
    expect(popover).to_be_visible()
    return popover


def row(popover: Locator, label: str) -> Locator:
    return popover.locator("[data-leika-connection-row]").filter(has_text=re.compile(f"^{label}"))


def test_the_badge_measures_the_connection_only_while_open(leika_server, leika_page):
    """Pings start with the popout, which shows the round trip and what
    crossed the socket; their answers stop at the socket instead of reaching
    the message handler."""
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
    leika_page.wait_for_timeout(2_500)
    assert pings == []

    popover = open_connection(leika_page)
    expect(popover.get_by_text("Connection", exact=True)).to_be_visible()
    expect(row(popover, "Quality")).to_contain_text(re.compile(r"Good|Fair|Poor"), timeout=10_000)
    expect(row(popover, "Latency")).to_contain_text("ms")
    assert pings
    expect(row(popover, "Down")).to_contain_text(re.compile(r"\d+(\.\d+)? [kMG]?B total\)"))
    expect(row(popover, "Messages")).to_contain_text(
        re.compile(r"[1-9]\d* in, [1-9]\d* out"), timeout=10_000
    )
    expect(row(popover, "Connected")).to_contain_text(re.compile(r"\d+s"))
    # Several ticks, so a clean console is not a race the first one won.
    leika_page.wait_for_timeout(2_500)
    assert [text for text in warnings if "unsupported" in text] == []


def test_the_badge_still_opens_on_a_phone(leika_page):
    """On the phone the badge sits beside the sheet's fold button."""
    leika_page.set_viewport_size({"width": 420, "height": 700})
    handle = leika_page.locator("[data-leika-bottom-panel-handle]")
    expect(handle).to_be_visible()
    assert handle.locator(TRIGGER).count() == 0
    expect(row(open_connection(leika_page), "Latency")).to_contain_text("ms", timeout=10_000)
    expect(handle).to_have_attribute("aria-expanded", "true")


def test_connection_badge_reports_connection_loss(leika_server, leika_page):
    """A hidden tab's lost connection is inactive until it becomes visible."""
    badge = leika_page.locator(TRIGGER)
    label = badge.locator("[data-leika-connection-label]")
    expect(label).to_have_text("Connected")
    expect(badge).to_have_attribute("aria-label", "Connected; connection details")
    # Headless browsers do not reliably hide a page brought behind another.
    leika_page.evaluate(
        """() => Object.defineProperty(document, "visibilityState", {
            configurable: true,
            value: "hidden",
        })"""
    )
    leika_server.stop()
    expect(label).to_have_text("Inactive", timeout=15_000)
    expect(badge).to_have_attribute("aria-label", "Inactive; connection details")
