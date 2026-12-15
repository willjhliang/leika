"""A click outside a popup dismisses it without reaching the embedded scene
under the pointer, whether that frame is same-origin or cross-origin."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .utils import box, find_gui_row


@pytest.fixture(params=["same-origin", "cross-origin"])
def scene(request, leika_server, leika_page):
    """A point on an embedded scene that counts its clicks, and its body."""
    origin = leika_server.url if request.param == "same-origin" else "http://embedded-scene.test"
    url = origin + "/dismissal-scene"
    leika_page.route(
        url + "*",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""<!doctype html><html><body data-clicks="0">
              <script>
                document.addEventListener('click', () => {
                  document.body.dataset.clicks = Number(document.body.dataset.clicks) + 1;
                });
              </script>
              Embedded scene
            </body></html>""",
        ),
    )
    leika_server.panes.add_viser(url, pane_id="dismissal-scene", title="Scene")
    iframe = leika_page.locator('iframe[title="Scene"]')
    body = iframe.content_frame.locator("body")
    expect(body).to_have_attribute("data-clicks", "0")
    bounds = box(iframe)
    # The scene's left side is clear of the control panel and its popups.
    return (bounds["x"] + bounds["width"] / 4, bounds["y"] + bounds["height"] / 2), body


def click_scene_twice(page, scene, closed) -> None:
    """The first click outside only closes `closed`; the second reaches the scene."""
    point, body = scene
    # Coordinates, because a locator click would wait out the very backdrop
    # this checks for.
    page.mouse.click(*point)
    expect(closed).to_be_hidden()
    expect(body).to_have_attribute("data-clicks", "0")
    page.mouse.click(*point)
    expect(body).to_have_attribute("data-clicks", "1")


@pytest.mark.parametrize(
    "kind", ["select", "searchable", "settings", "connection", "color", "folder", "form"]
)
def test_popups_dismiss_over_an_iframe_without_clicking_through(kind, gui, leika_page, scene):
    gui.add_text("Persistent", "unchanged")
    persistent = find_gui_row(leika_page, "Persistent").get_by_role("textbox")
    expect(persistent).to_be_visible()
    if kind in ("select", "searchable"):
        gui.add_dropdown("Choice", ("First", "Second"), searchable=kind == "searchable")
        trigger = find_gui_row(leika_page, "Choice").get_by_role("combobox")
        slot = "combobox-content" if kind == "searchable" else "select-content"
        popup = leika_page.locator(f'[data-slot="{slot}"]')
    else:
        if kind == "color":
            gui.add_color("Color", initial_value=(10, 20, 30))
        elif kind == "folder":
            with gui.add_folder("Popup", popup=True):
                gui.add_text("Field", "unchanged")
            kind = "popup"
        elif kind == "form":
            with gui.add_form(label="Form"):
                gui.add_text("Field", "unchanged")
        trigger = leika_page.locator(f"[data-leika-{kind}-trigger]")
        popup = leika_page.locator(f"[data-leika-{kind}-popover]")

    trigger.click()
    expect(popup).to_be_visible()
    click_scene_twice(leika_page, scene, popup)
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(persistent).to_be_visible()


@pytest.mark.parametrize("searchable", [False, True])
def test_nested_dropdown_selection_and_dismissal(searchable, gui, leika_page, scene):
    with gui.add_folder("Popup", popup=True):
        dropdown = gui.add_dropdown("Choice", ("First", "Second"), searchable=searchable)
    outer_trigger = leika_page.locator("[data-leika-popup-trigger]")
    outer_trigger.click()
    parent = leika_page.locator("[data-leika-popup-popover]")
    trigger = parent.get_by_role("combobox")
    search = leika_page.get_by_role("combobox", name="Search options")
    menu = leika_page.locator(f'[data-slot="{"combobox" if searchable else "select"}-content"]')

    # Choosing, then Escape, close the menu and leave its parent open.
    trigger.click()
    expect(menu).to_be_visible()
    if searchable:
        search.fill("Second")
    leika_page.get_by_role("option", name="Second", exact=True).click()
    expect(menu).to_be_hidden()
    expect(trigger).to_contain_text("Second")
    expect(parent).to_be_visible()
    trigger.click()
    expect(menu).to_be_visible()
    if searchable:
        # The popup can paint before focus moves into its search box.
        expect(search).to_be_focused()
    leika_page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_have_attribute("aria-expanded", "false")
    expect(parent).to_be_visible()

    # A click outside closes both, without reaching the scene. It comes once
    # the menu has opened, as a person's would: Base UI lets a nested popup's
    # outside press reach its parent only after an effect that runs once the
    # popup opens, so a press in its first frames closes the menu alone.
    trigger.click()
    expect(menu).to_be_visible()
    menu.evaluate(
        "e => new Promise(requestAnimationFrame)"
        ".then(() => Promise.all(e.getAnimations().map((a) => a.finished)))"
    )
    if not searchable:
        # The press lands on the select's backdrop, which the select's closing
        # removes, and the parent takes the click as an outside press only if
        # the browser still sends it there: WebKit never does, and Firefox
        # not when it is slow, so a first click may close the select alone.
        # Base UI keeps the parent's backdrop inert until the select has
        # closed, so a click in that moment would reach the scene; a second
        # click waits for the parent to close or its backdrop to return.
        point, body = scene
        leika_page.mouse.click(*point)
        expect(menu).to_be_hidden()
        leika_page.wait_for_function(
            "([x, y]) => !document.querySelector('[data-leika-popup-popover]').checkVisibility()"
            " || document.elementFromPoint(x, y)?.getAttribute('role') === 'presentation'",
            arg=list(point),
        )
        if parent.is_visible():
            leika_page.mouse.click(*point)
            expect(parent).to_be_hidden()
        expect(body).to_have_attribute("data-clicks", "0")
        leika_page.mouse.click(*point)
        expect(body).to_have_attribute("data-clicks", "1")
    else:
        click_scene_twice(leika_page, scene, parent)
    expect(outer_trigger).to_have_attribute("aria-expanded", "false")
    assert dropdown.value == "Second"
