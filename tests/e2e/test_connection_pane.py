"""The connection status and its popout; `connectionStats.test.ts` tests the
arithmetic, and test_settings.py the status on the phone."""

from __future__ import annotations

import re

from playwright.sync_api import Locator, expect

from leika import _messages

TRIGGER = "[data-leika-connection-trigger]"


def test_the_status_measures_the_connection_only_while_open_and_reports_its_loss(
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
    status = leika_page.locator(TRIGGER)
    label = status.locator("[data-leika-connection-label]")
    expect(label).to_have_text("Connected")
    expect(status).to_have_attribute("aria-label", "Connected; connection details")
    leika_page.wait_for_timeout(2_500)
    assert pings == []

    status.click()
    popover = leika_page.locator("[data-leika-connection-popover]")
    expect(popover.get_by_text("Connection", exact=True)).to_be_visible()

    def row(label: str) -> Locator:
        rows = popover.locator("[data-leika-connection-row]")
        return rows.filter(has_text=re.compile(f"^{label}"))

    expect(row("Quality")).to_contain_text(re.compile(r"Good|Fair|Poor"), timeout=10_000)
    expect(row("Latency")).to_contain_text("ms")
    assert pings
    expect(row("Down")).to_contain_text(re.compile(r"\d+(\.\d+)? [kMG]?B total\)"))
    messages = re.compile(r"[1-9]\d* in, [1-9]\d* out")
    expect(row("Messages")).to_contain_text(messages, timeout=10_000)
    expect(row("Connected")).to_contain_text(re.compile(r"\d+s"))
    # Several ticks, so a clean console is not a race the first one won.
    leika_page.wait_for_timeout(2_500)
    assert [text for text in warnings if "unsupported" in text] == []

    # Headless browsers do not reliably hide a page brought behind another.
    leika_page.evaluate(
        """() => Object.defineProperty(document, "visibilityState", {
            configurable: true,
            value: "hidden",
        })"""
    )
    leika_server.stop()
    expect(label).to_have_text("Inactive", timeout=15_000)
    expect(status).to_have_attribute("aria-label", "Inactive; connection details")
