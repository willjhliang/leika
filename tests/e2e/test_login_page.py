"""The password page: it says why it refused, shows when it is checking,
and paints whole, in its own fonts, from the first frame."""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, Route, expect

import leika
from leika._transport._auth import AUTH_PATH, MAX_PASSWORD_FAILURES, PASSWORD_HEADER

from .utils import READY, box, find_free_port

PASSWORD = "open sesame"


@pytest.fixture()
def protected() -> Generator[leika.Server, None, None]:
    server = leika.Server(host="127.0.0.1", port=find_free_port(), password=PASSWORD, verbose=False)
    try:
        yield server
    finally:
        server.stop()


def submit(page: Page, password: str) -> None:
    field = page.get_by_label("Password", exact=True)
    field.fill(password)
    field.press("Enter")


def test_a_refusal_says_why_and_selects_the_field_for_another_try(protected, page):
    page.goto(protected.url)
    field = page.get_by_label("Password", exact=True)
    error = page.get_by_role("alert")
    expect(field).to_have_attribute("name", "password")
    expect(field).to_be_focused()
    expect(error).to_be_hidden()
    # The message grows the card below the field: nothing above it moves.
    card = page.locator("form")
    resting = box(card)["y"], box(field)["y"]

    submit(page, "wrong")
    expect(error).to_have_text("Wrong password. Try again.")
    assert (box(card)["y"], box(field)["y"]) == resting
    expect(field).to_have_attribute("aria-invalid", "true")
    expect(field).to_have_attribute("aria-describedby", "error")
    expect(field).to_be_focused()
    assert field.evaluate("e => [e.selectionStart, e.selectionEnd]") == [0, len("wrong")]
    # Reduced motion keeps the message and drops the shake.
    assert page.get_by_role("button").evaluate("e => e.getAnimations().length") == 0

    # Locked out, even the right password is refused for a while.
    for _ in range(MAX_PASSWORD_FAILURES):
        request = urllib.request.Request(
            f"{protected.url.rstrip('/')}{AUTH_PATH}", headers={PASSWORD_HEADER: "wrong"}
        )
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(request)
    submit(page, PASSWORD)
    expect(error).to_have_text("Too many attempts. Wait a minute, then try again.")

    protected.stop()
    submit(page, PASSWORD)
    expect(error).to_have_text("Cannot reach the server. Check the connection and try again.")
    assert (box(card)["y"], box(field)["y"]) == resting


def test_the_button_is_busy_while_the_password_is_checked(protected, page):
    held: list[Route] = []

    def hold(route: Route) -> None:
        # Playwright tags the handler, which a builtin's bound method refuses.
        held.append(route)

    page.route(f"**{AUTH_PATH}", hold)
    page.goto(protected.url)
    button = page.get_by_role("button")
    expect(button).to_have_text("Unlock")
    submit(page, PASSWORD)
    expect(button).to_have_text("Unlocking…")
    expect(button).to_be_disabled()
    held[0].continue_()
    page.wait_for_selector(READY, timeout=15_000)


def test_the_page_carries_its_fonts_and_tints_the_browser_chrome(protected, page):
    """Its two typefaces come inline, so nothing it draws shifts as they
    load and nothing but the page is served before the password."""
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.goto(protected.url)
    page.evaluate("() => document.fonts.ready")
    assert requests == [page.url]
    # Firefox quotes a family's name, as written in its `@font-face` rule.
    families = page.evaluate(
        """() => [...document.fonts].filter(f => f.status === 'loaded')
            .map(f => f.family.replace(/^"(.*)"$/, '$1'))"""
    )
    assert sorted(families) == ["Almarai", "Geist Variable"]
    background = page.evaluate(
        "() => getComputedStyle(document.documentElement).getPropertyValue('--background').trim()"
    )
    expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", background)


def test_a_finger_gets_a_field_that_does_not_zoom_the_page(protected, page):
    """Mobile browsers zoom into a field set below 16px when it takes focus."""
    phone = page.context.browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    try:
        touch = phone.new_page()
        touch.goto(protected.url)
        field = touch.get_by_label("Password", exact=True)
        assert field.evaluate("e => getComputedStyle(e).fontSize") == "16px"
    finally:
        phone.close()
    page.goto(protected.url)
    assert (
        page.get_by_label("Password", exact=True).evaluate("e => getComputedStyle(e).fontSize")
        == "13px"
    )


def test_a_wrong_password_shakes_the_button_unless_motion_is_reduced(protected, page):
    page.emulate_media(reduced_motion="no-preference")
    page.goto(protected.url)
    submit(page, "wrong")
    expect(page.get_by_role("alert")).to_have_text("Wrong password. Try again.")
    assert page.get_by_role("button").evaluate(
        "e => e.getAnimations().map(a => a.animationName)"
    ) == ["shake"]
