from __future__ import annotations

import re
import threading
import time

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

import leika

from .utils import (
    assert_dialog_on_top,
    box,
    center,
    drag,
    find_gui_input,
    find_gui_row,
    open_leika,
    record_frames,
    recorded_frames,
    touch_drag,
    wait_until,
)

# Braces and `<br>` once failed the whole document, read as MDX; READMEs
# written for GitHub contain both.
GITHUB_DOC = """\
## Heading

With **bold** in it. Paths look like `runs/seed{3,6}`, and sets like {3.0, 6.0}.

| what | detail |
|---|---|
| a table cell | first line<br>second line |

[example](https://example.com)
"""


def test_core_controls_render_and_update(gui, leika_page):
    page = leika_page
    prose = gui.add_text(None, GITHUB_DOC, editable=False, markdown=True, multiline=True)
    checkbox = gui.add_checkbox("Enabled", initial_value=True)
    text = gui.add_text("Name", initial_value="Leika")
    gui.add_text("Status", "**ready**", editable=False)
    dropdown = gui.add_dropdown("Mode", options=("Fast", "Accurate"), searchable=True)
    options = tuple(f"Option {index}" for index in range(1, 9))
    plain = gui.add_dropdown("Many", options=options, initial_value="Option 6")
    gui.add_button("Run")
    group = gui.add_button(("One", "Two", "Three"), label="Render mode")
    clicks: list[str] = []
    group.on_click(lambda event: clicks.append(event.target.value))

    expect(page.get_by_role("heading", name="Heading")).to_be_visible(timeout=15_000)
    expect(page.locator("strong", has_text="bold")).to_be_visible()
    expect(page.get_by_text("runs/seed{3,6}")).to_be_visible()
    # Code is a chip on the text box's own tint.
    chip, tint = page.get_by_text("runs/seed{3,6}").evaluate(
        """el => [el, el.closest('[data-leika-text-reading]')].map(
             node => getComputedStyle(node).backgroundColor)"""
    )
    assert chip not in (tint, "rgba(0, 0, 0, 0)"), (chip, tint)
    expect(page.get_by_text("and sets like {3.0, 6.0}")).to_be_visible()
    expect(page.get_by_role("table")).to_be_visible()
    assert page.locator("td br").count() == 1
    rel = page.get_by_role("link", name="example").get_attribute("rel")
    assert {"noreferrer", "noopener"} <= set((rel or "").split())
    reading = page.locator("[data-leika-text-reading]")
    expect(reading).to_have_count(2)
    assert reading.first.locator("input, textarea").count() == 0
    # Without `markdown`, markup is shown rather than interpreted, tinted
    # unlike the editable box beside it.
    literal = find_gui_row(page, "Status").locator("[data-leika-text-reading]")
    expect(literal).to_have_text("**ready**")
    name = find_gui_input(page, "Name")
    tint, editable = (
        locator.evaluate("el => getComputedStyle(el).backgroundColor")
        for locator in (literal, name)
    )
    assert tint not in (editable, "rgba(0, 0, 0, 0)"), (tint, editable)
    prose.value = "### Later"
    expect(page.get_by_role("heading", name="Later")).to_be_visible()

    enabled = find_gui_row(page, "Enabled").get_by_role("checkbox")
    expect(enabled).to_be_checked()
    enabled.click()
    wait_until(lambda: checkbox.value is False)

    expect(name).to_have_value("Leika")
    text.value = "Updated"
    expect(name).to_have_value("Updated")
    expect(name.locator("xpath=parent::*")).to_have_attribute("data-slot", "field-content")
    name.fill("Grace")
    wait_until(lambda: text.value == "Grace")

    mode_row = find_gui_row(page, "Mode")
    mode = mode_row.locator('[data-slot="combobox-trigger"]')
    expect(mode).to_be_visible()
    expect(mode_row.locator('[data-slot="select-trigger"]')).to_have_count(0)
    mode.click()
    page.get_by_role("combobox", name="Search options").fill("accu")
    expect(page.get_by_role("option", name="Fast", exact=True)).to_have_count(0)
    page.get_by_role("option", name="Accurate", exact=True).click()
    wait_until(lambda: dropdown.value == "Accurate")
    expect(mode).to_contain_text("Accurate")

    # A plain Select has no filter box, and opens with the current option over
    # its trigger, so earlier options sit above it.
    many_row = find_gui_row(page, "Many")
    trigger = many_row.locator('[data-slot="select-trigger"]')
    expect(trigger).to_contain_text("Option 6")
    expect(many_row.locator('[data-slot="combobox-trigger"]')).to_have_count(0)
    trigger.click()
    popup = page.locator('[data-slot="select-content"]')
    expect(popup).to_be_visible()
    expect(page.get_by_role("combobox", name="Search options")).to_have_count(0)
    assert popup.evaluate(
        """el => el.dataset.alignTrigger === "true"
            && el.querySelector('[data-slot="select-item"]').getBoundingClientRect().top
            < document.querySelector('[data-slot="select-trigger"]').getBoundingClientRect().top"""
    )
    page.get_by_role("option", name="Option 5", exact=True).click()
    wait_until(lambda: plain.value == "Option 5")
    expect(trigger).to_contain_text("Option 5")
    plain.value = "Option 2"
    expect(trigger).to_contain_text("Option 2")

    run_button = page.get_by_role("button", name="Run")
    expect(run_button.locator("xpath=ancestor::*[@data-leika-gui-container][1]")).to_be_visible()

    # A button group reports a repeat press too, and marks none of its buttons.
    row = find_gui_row(page, "Render mode")
    two = row.get_by_role("button", name="Two", exact=True)
    two.click()
    wait_until(lambda: group.value == "Two" and clicks == ["Two"])
    two.click()
    wait_until(lambda: len(clicks) >= 2)
    assert clicks == ["Two", "Two"]
    # Presses of two buttons inside one send interval are two presses.
    row.evaluate(
        """row => ["One", "Three"].forEach(text =>
             [...row.querySelectorAll("button")].find(
               button => button.textContent === text).click())"""
    )
    wait_until(lambda: len(clicks) >= 4)
    assert clicks == ["Two", "Two", "One", "Three"]
    for option in (row.get_by_role("button", name="One", exact=True), two):
        assert option.get_attribute("aria-pressed") is None
        assert option.get_attribute("data-state") is None


def test_corners_are_squircles_and_circles_stay_round(gui, leika_page):
    """Every rounded corner is a squircle, so a pill is a continuous capsule,
    at radii scaled to keep a round corner's softness; a circle stays one.
    A browser without `corner-shape` draws round corners at the radii as
    written."""
    page = leika_page
    gui.add_text("Name", "Leika")
    gui.add_button("Run")
    gui.add_slider("Gain", 0.5, min=0.0, max=1.0, step=0.1)
    gui.add_list("Density", [("Default", True), "Compact"], mark="radio")
    with gui.add_folder("Section"):
        gui.add_checkbox("Enabled", initial_value=False)

    def shape(locator: Locator) -> str:
        return locator.evaluate(
            "e => getComputedStyle(e).getPropertyValue('corner-top-left-shape')"
        )

    squircle, round_ = "superellipse(2)", "superellipse(1)"
    expect(page.get_by_role("button", name="Run")).to_be_visible(timeout=15_000)
    scale = page.evaluate(
        "getComputedStyle(document.documentElement).getPropertyValue('--leika-corner-scale')"
    )
    if not page.evaluate("CSS.supports('corner-shape', 'squircle')"):
        assert float(scale) == 1, scale
        return
    assert float(scale) > 1, scale
    for rounded in (
        page.locator('[data-testid="control-panel"]'),
        page.locator("[data-leika-section-trigger]"),
        find_gui_input(page, "Name"),
        page.get_by_role("button", name="Run"),
        find_gui_row(page, "Enabled").get_by_role("checkbox"),
    ):
        assert shape(rounded) == squircle, rounded
    for circle in (
        page.locator("[data-leika-settings-trigger]"),
        page.locator('[data-slot="slider-thumb"]'),
        page.locator('[data-slot="radio-group-item"]').first,
    ):
        assert shape(circle) == round_, circle


def test_button_and_upload_hints_and_a_multi_part_upload(gui, leika_page):
    gui.add_button("Hinted action", hint="Runs the action once.", color="inverse")
    gui.add_upload_button("Import image", hint="Choose a PNG image.", mime_type="image/png")
    upload = gui.add_upload_button("Import recording", mime_type="application/octet-stream")

    for name, hint in (
        ("Hinted action", "Runs the action once."),
        ("Import image", "Choose a PNG image."),
    ):
        button = leika_page.get_by_role("button", name=name, exact=True)
        expect(button).to_have_attribute("data-slot", "button")
        button.hover()
        expect(leika_page.locator('[data-slot="tooltip-content"]', has_text=hint)).to_be_visible()
    file_input = leika_page.locator('input[type="file"][accept="image/png"]')
    expect(file_input).to_have_count(1)
    expect(file_input).to_be_hidden()

    # One byte into a second chunk exercises the first ACK, a cumulative ACK and the final ACK.
    contents = bytes(range(256)) * 2048 + b"!"
    leika_page.locator('input[type="file"][accept="application/octet-stream"]').set_input_files(
        {"name": "recording.bin", "mimeType": "application/octet-stream", "buffer": contents}
    )
    wait_until(lambda: upload.value.name == "recording.bin" and upload.value.content == contents)
    expect(leika_page.get_by_role("button", name="Import recording")).to_be_enabled()
    expect(leika_page.locator("[data-leika-upload-error]")).to_have_count(0)
    expect(leika_page.locator('[data-slot="progress"]')).to_have_count(0)


def test_an_upload_shows_its_named_progress_only_once_it_takes_a_while(gui, leika_page):
    """A quick upload never flashes a bar, nor moves the rows below it."""
    upload = gui.add_upload_button("Import recording", color="inverse")
    button = leika_page.get_by_role("button", name="Import recording")
    expect(button).to_have_attribute("data-leika-button", "true")
    expect(button).to_have_attribute("data-leika-button-color", "inverse")
    progress = leika_page.get_by_role("progressbar", name="Uploading slow.bin")

    # Python's lock held, the server acknowledges nothing until it is free.
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with gui._lock:
            held.set()
            release.wait(5.0)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert held.wait(2.0)
        record_frames(
            leika_page,
            """() => [
              performance.now(),
              document.querySelector("[data-leika-button]").disabled,
              !!document.querySelector('[data-slot="progress"]'),
            ]""",
        )
        leika_page.locator('input[type="file"]').set_input_files(
            {"name": "slow.bin", "mimeType": "application/octet-stream", "buffer": b"abc"}
        )
        expect(progress).to_be_visible()
        leika_page.wait_for_function("() => window.__leikaFrames.some(frame => frame[2])")
        frames = recorded_frames(leika_page)
    finally:
        release.set()
        holder.join()
    started = next(time for time, disabled, _ in frames if disabled)
    shown = next(time for time, _, bar in frames if bar)
    # The bar waits 200 ms; frames sample both moments, a loaded runner's
    # frames as much as 50 ms apart.
    assert shown - started >= 150, (started, shown)
    wait_until(lambda: upload.value is not None and upload.value.name == "slow.bin")
    expect(leika_page.locator('[data-slot="progress"]')).to_have_count(0)


def test_an_upload_stopped_by_disabling_its_button_says_so_until_it_is_enabled(gui, leika_page):
    upload = gui.add_upload_button("Import recording")
    button = leika_page.get_by_role("button", name="Import recording")
    error = leika_page.locator("[data-leika-upload-error]")
    # Python's lock held, the server takes the upload only once the button is
    # disabled.
    held, release = threading.Event(), threading.Event()

    def disable_while_held() -> None:
        with gui._lock:
            held.set()
            release.wait(5.0)
            upload.disabled = True

    holder = threading.Thread(target=disable_while_held)
    holder.start()
    try:
        assert held.wait(2.0)
        leika_page.locator('input[type="file"]').set_input_files(
            {"name": "data.bin", "mimeType": "application/octet-stream", "buffer": b"abc"}
        )
        expect(button).to_be_disabled()
    finally:
        release.set()
        holder.join()
    expect(error).to_have_text("The upload stopped because the button was disabled.")
    assert upload.value.content == b""
    upload.disabled = False
    expect(button).to_be_enabled()
    expect(error).to_have_count(0)


def open_form(page: Page) -> Locator:
    popover = page.locator("[data-leika-form-popover]")
    if not popover.is_visible():
        page.locator("[data-leika-form-trigger]").click()
        expect(popover).to_be_visible()
    return popover


def test_forms_open_from_one_row_into_a_popout_or_send_from_a_mini_row(gui, leika_page):
    """Submit, Enter and a Python submit all reach Python and close the popout,
    and Reset restores the declared values. The buttons stay below the fields
    for a client that watched the form being built, one that arrives to find
    it finished, and a field added afterwards."""
    page = leika_page
    submits: list[int] = []
    with gui.add_form(label="Profile") as form:
        name = gui.add_text("Name", initial_value="Ada")
        gui.add_checkbox("Subscribe", initial_value=False)
    form.on_submit(lambda _: submits.append(len(submits) + 1))
    sent: list[str] = []
    with gui.add_form(mini=True) as mini:
        query = gui.add_text("Search", initial_value="")
    mini.on_submit(lambda _: sent.append(query.value))

    trigger = find_gui_row(page, "Profile").locator("[data-leika-form-trigger]")
    expect(trigger).to_have_text("Open form")
    expect(trigger).to_have_attribute("data-leika-button-color", "default")
    # The mini form has no trigger.
    expect(page.locator("[data-leika-form-trigger]")).to_have_count(1)
    expect(page.get_by_label("Name")).to_be_hidden()

    def assert_submit_is_last() -> None:
        open_form(page)
        save = page.get_by_role("button", name="Submit", exact=True)
        button = box(save)
        rows = page.locator("form", has=save).locator("[data-leika-gui-row]")
        for index in range(rows.count()):
            row = rows.nth(index)
            if row.get_by_role("button", name="Submit", exact=True).count():
                continue
            bounds = box(row)
            assert bounds["y"] + bounds["height"] <= button["y"] + 0.5, (index, bounds, button)

    assert_submit_is_last()
    popout = open_form(page)
    field = popout.get_by_label("Name")
    field.fill("Edited")
    wait_until(lambda: name.value == "Edited")
    popout.get_by_role("button", name="Reset", exact=True).click()
    wait_until(lambda: name.value == "Ada")
    expect(field).to_have_value("Ada")
    expect(popout).to_be_visible()
    assert submits == []

    popout.get_by_role("button", name="Submit", exact=True).click()
    wait_until(lambda: submits == [1])
    expect(popout).to_be_hidden()

    # Not waiting on the edit lets the submit share its throttle window, which
    # once replaced the edit; WebsocketUtils.test.ts pins that case.
    field = open_form(page).get_by_label("Name")
    field.fill("Grace")
    field.press("Enter")
    wait_until(lambda: submits == [1, 2])
    assert name.value == "Grace"
    expect(popout).to_be_hidden()

    open_form(page)
    form.submit_form()
    wait_until(lambda: submits == [1, 2, 3])
    expect(popout).to_be_hidden()

    page.reload()
    assert_submit_is_last()
    with form:
        gui.add_text("Nickname", initial_value="")
    expect(find_gui_row(page, "Nickname")).to_be_visible()
    assert_submit_is_last()
    page.keyboard.press("Escape")

    # The mini form's round send button ends its field's row.
    search = find_gui_input(page, "Search")
    send = page.locator("[data-leika-form-send]")
    expect(search).to_be_visible()
    bounds = box(send)
    assert bounds["width"] == bounds["height"], bounds
    search.fill("comets")
    wait_until(lambda: query.value == "comets")
    send.click()
    wait_until(lambda: sent == ["comets"])
    search.fill("again")
    wait_until(lambda: query.value == "again")
    search.press("Enter")
    wait_until(lambda: sent == ["comets", "again"])

    # Without a label, the trigger takes the whole row.
    with gui.add_form():
        gui.add_text("Comment", initial_value="")
    triggers = page.locator("[data-leika-form-trigger]")
    expect(triggers).to_have_count(2)
    assert box(triggers.nth(1))["width"] > box(trigger)["width"]
    assert triggers.nth(1).locator("xpath=ancestor::*[@data-leika-gui-row]").count() == 0


def test_a_popup_opens_folder_like_contents_from_a_labeled_row(gui, leika_page):
    with gui.add_folder("Render options", popup=True) as popup:
        axes = gui.add_checkbox("Show axes", initial_value=True)
        with gui.add_folder("Advanced"):
            gui.add_number("Line width", initial_value=2.0)

    trigger = find_gui_row(leika_page, "Render options").locator("[data-leika-popup-trigger]")
    expect(trigger).to_have_text("Open popup")
    expect(trigger.locator("svg")).to_have_class(re.compile("lucide-panel-top-open"))
    expect(leika_page.get_by_role("checkbox", name="Show axes")).to_have_count(0)

    trigger.click()
    popout = leika_page.locator("[data-leika-popup-popover]")
    checkbox = popout.get_by_role("checkbox", name="Show axes")
    expect(checkbox).to_be_checked()
    expect(popout.get_by_text("Advanced", exact=True)).to_be_visible()
    checkbox.click()
    wait_until(lambda: axes.value is False)

    popup.label = "Updated options"
    expect(find_gui_row(leika_page, "Updated options")).to_be_visible()
    expect(popout).to_be_visible()
    leika_page.keyboard.press("Escape")
    expect(popout).to_be_hidden()

    # An empty popup is disabled until it has contents.
    empty = gui.add_folder("Empty popup", popup=True)
    empty_trigger = find_gui_row(leika_page, "Empty popup").locator("[data-leika-popup-trigger]")
    expect(empty_trigger).to_be_disabled()
    with empty:
        late = gui.add_text("Late field", initial_value="")
    expect(empty_trigger).to_be_enabled()
    empty_trigger.click()
    late_field = leika_page.get_by_role("textbox", name="Late field")
    expect(late_field).to_be_visible()
    late.remove()
    expect(late_field).to_have_count(0)
    expect(empty_trigger).to_have_attribute("aria-expanded", "false")

    popup.visible = False
    expect(leika_page.locator("[data-leika-popup-popover]:visible")).to_have_count(0)
    expect(leika_page.get_by_role("button", name="Open popup")).to_have_count(1)


def test_marked_slider_drag_survives_unrelated_streaming_rerenders(gui, leika_page):
    marks = ((0.0, "low"), (5.0, "mid"), (10.0, "high"))
    hint = "Tooltip stays structurally stable while dragging."
    slider = gui.add_slider(
        "Streaming slider", min=0.0, max=10.0, step=0.1, initial_value=1.0, marks=marks, hint=hint
    )
    stream = gui.add_number("Streaming counter", initial_value=0, disabled=True)

    row = find_gui_row(leika_page, "Streaming slider")
    thumb = row.locator('[data-slot="slider-thumb"]')
    expect(thumb).to_be_visible()
    annotations = row.locator("[data-leika-slider-annotations]")
    labels = annotations.locator("[data-leika-slider-mark-label]")
    expect(labels).to_have_count(3)
    edges = box(annotations)
    for index in range(3):
        label = box(labels.nth(index))
        assert label["x"] >= edges["x"] - 0.5
        assert label["x"] + label["width"] <= edges["x"] + edges["width"] + 0.5
    assert annotations.evaluate("element => element.scrollWidth <= element.clientWidth")

    stop_stream, stream_started = threading.Event(), threading.Event()
    stream_errors: list[BaseException] = []

    def update_unrelated_handle() -> None:
        counter = 0
        try:
            while not stop_stream.wait(0.005):
                counter += 1
                stream.value = counter
                stream_started.set()
        except BaseException as error:
            stream_errors.append(error)

    def value() -> float:
        return float(row.get_by_role("slider").get_attribute("aria-valuenow") or "0")

    producer = threading.Thread(target=update_unrelated_handle, daemon=True)
    producer.start()
    try:
        assert stream_started.wait(timeout=1.0)
        start_x, y = center(thumb)
        track = box(row.locator('[data-slot="slider-track"]'))
        destination_x = track["x"] + track["width"] * 0.88
        leika_page.mouse.move(start_x, y)
        leika_page.mouse.down()
        for step in range(1, 25):
            leika_page.mouse.move(start_x + (destination_x - start_x) * step / 24, y)
            leika_page.wait_for_timeout(8)
        leika_page.mouse.up()

        released = value()
        assert released >= 7.5
        samples = []
        for _ in range(20):
            samples.append(value())
            leika_page.wait_for_timeout(20)
        assert min(samples) >= released - 0.11, (released, samples)
        wait_until(lambda: abs(float(slider.value) - released) <= 0.11)
        assert value() >= released - 0.11
    finally:
        stop_stream.set()
        producer.join(timeout=2.0)
    assert not producer.is_alive()
    assert stream_errors == []


def test_a_multi_slider_takes_track_clicks_and_keys_and_stops_if_disabled_mid_drag(gui, leika_page):
    handle = gui.add_multi_slider(
        "Accessible range", min=0.1, max=1.1, step=0.2, initial_value=(0.1, 0.5, 1.1)
    )
    slider = find_gui_row(leika_page, "Accessible range").locator('[data-leika-slider="multi"]')
    roles = slider.get_by_role("slider")
    thumbs = slider.locator('[data-slot="slider-thumb"]')
    expect(thumbs).to_have_count(3)
    expect(roles).to_have_count(3)

    track = box(slider.locator('[data-slot="slider-track"]'))
    leika_page.mouse.click(track["x"] + track["width"] * 0.72, track["y"] + track["height"] / 2.0)
    wait_until(lambda: handle.value == (0.1, 0.5, 0.9))
    expect(roles.nth(2)).to_have_attribute("aria-valuenow", "0.9")

    middle = roles.nth(1)
    for name, value in (
        ("type", "range"),
        ("aria-orientation", "horizontal"),
        ("min", "0.1"),
        ("max", "1.1"),
        ("aria-label", "Accessible range handle 2"),
    ):
        expect(middle).to_have_attribute(name, value)
    middle.focus()
    middle.press("ArrowRight")
    wait_until(lambda: handle.value == (0.1, 0.7, 0.9))
    expect(middle).to_have_attribute("aria-valuenow", "0.7")

    # Disabled mid-drag, the thumb stays where the drag had taken it.
    start_x, y = center(thumbs.nth(1))
    leika_page.mouse.move(start_x, y)
    leika_page.mouse.down()
    leika_page.mouse.move(start_x - track["width"] * 0.25, y)
    wait_until(lambda: handle.value[1] != 0.7)
    handle.disabled = True
    leika_page.wait_for_timeout(150)
    value_when_disabled = handle.value
    leika_page.mouse.move(start_x - track["width"] * 0.55, y)
    leika_page.wait_for_timeout(150)
    leika_page.mouse.up()
    assert handle.value == value_when_disabled


def test_a_slider_takes_clicks_a_little_off_its_track(gui, leika_page):
    """The 4px track takes clicks within 8px of it, short of the rows beside
    it, with no change to layout."""
    gui.add_checkbox("Above", True)
    handle = gui.add_slider("Gain", min=0.0, max=1.0, step=0.1, initial_value=0.0)
    gui.add_checkbox("Below", True)
    row = find_gui_row(leika_page, "Gain")
    height = box(row)["height"]
    track = box(row.locator('[data-slot="slider-track"]'))
    middle = track["y"] + track["height"] / 2
    leika_page.mouse.click(track["x"] + track["width"] * 0.5, middle - 6)
    wait_until(lambda: handle.value == 0.5)
    leika_page.mouse.click(track["x"] + track["width"] * 0.8, middle + 6)
    wait_until(lambda: handle.value == 0.8)
    assert box(row)["height"] == height
    # The rows beside it keep every point of their own.
    x = track["x"] + track["width"] / 2
    for name, edge in (("Above", "bottom"), ("Below", "top")):
        bounds = box(find_gui_row(leika_page, name))
        y = bounds["y"] + (bounds["height"] - 1 if edge == "bottom" else 1)
        assert not leika_page.evaluate(
            "([x, y]) => !!document.elementFromPoint(x, y).closest('[data-slot=slider]')",
            [x, y],
        ), name


def test_page_keys_move_a_slider_ten_steps(gui, leika_page):
    gain = gui.add_slider("Gain", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    span = gui.add_multi_slider("Span", min=0, max=100, step=2, initial_value=(20, 60))
    thumb = leika_page.get_by_role("slider", name="Gain", exact=True)
    thumb.focus()
    for key, value in (("PageUp", 0.6), ("Shift+ArrowRight", 0.7), ("PageDown", 0.6)):
        thumb.press(key)
        wait_until(lambda: abs(gain.value - value) < 1e-9)
    leika_page.get_by_role("slider", name="Span handle 1", exact=True).press("PageUp")
    wait_until(lambda: span.value == (40, 60))


def test_a_finger_takes_a_slider_only_by_moving_sideways(leika_server, page):
    """On a touch screen a tap sets a slider and a sideways drag slides it,
    but a vertical swipe across it scrolls the sheet and leaves the value."""
    gain = leika_server.gui.add_slider("Gain", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    for index in range(30):
        leika_server.gui.add_checkbox(f"Row {index + 1}", True)
    context = page.context.browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        track = box(find_gui_row(phone, "Gain").locator('[data-slot="slider-track"]'))
        y = track["y"] + track["height"] / 2

        def at(fraction: float) -> float:
            return track["x"] + track["width"] * fraction

        phone.touchscreen.tap(at(0.2), y)
        wait_until(lambda: gain.value < 0.3)
        touch_drag(phone, (at(0.2), y), (at(0.8), y))
        wait_until(lambda: gain.value > 0.7)
        phone.wait_for_timeout(200)  # The drag's last value lands.
        slid = gain.value
        body = phone.locator("[data-leika-bottom-panel] [data-leika-panel-body]")
        touch_drag(phone, (at(0.5), y), (at(0.5) + 5, y - 150))
        wait_until(lambda: body.evaluate("element => element.scrollTop") > 0)
        phone.wait_for_timeout(200)
        assert gain.value == slid
    finally:
        context.close()


def test_slider_thumbs_place_when_shown_and_the_number_box_is_opt_in(gui, leika_page):
    gui.configure_theme(control_layout="floating")
    gui.add_text(None, "Body", editable=False, markdown=True)
    panel = leika_page.get_by_test_id("control-panel")
    fold = panel.locator("[data-leika-panel-drag-space]")
    expect(leika_page.get_by_text("Body", exact=True)).to_be_visible()
    fold.press("Enter")
    expect(panel).to_have_attribute("data-leika-collapsed", "true")
    gui.add_slider("Hidden slider", min=0.0, max=1.0, step=0.01, initial_value=0.75)
    plain = gui.add_slider("Trail", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    gui.add_slider("Speed", min=0.0, max=1.0, step=0.01, initial_value=0.5, show_value=True)
    expect(panel.locator('[data-slot="slider-thumb"]')).to_have_count(3)

    # Laid out while the panel is collapsed, the slider still places its
    # thumb once shown.
    fold.press("Enter")
    expect(panel).not_to_have_attribute("data-leika-collapsed", "true")
    row = find_gui_row(leika_page, "Hidden slider")
    thumb = row.locator('[data-slot="slider-thumb"]')
    expect(thumb).to_be_visible()
    track = box(row.locator('[data-slot="slider-track"]'))
    knob = box(thumb)
    fill = box(row.locator('[data-slot="slider-range"]'))
    # Edge-aligned: the knob travels the track less its own width.
    expected = track["x"] + knob["width"] / 2 + 0.75 * (track["width"] - knob["width"])
    assert abs(knob["x"] + knob["width"] / 2 - expected) < 2
    assert abs(fill["x"] + fill["width"] - expected) < 2

    plain_row = find_gui_row(leika_page, "Trail")
    shown_row = find_gui_row(leika_page, "Speed")
    expect(plain_row.locator("[data-leika-slider]")).to_be_visible()
    expect(plain_row.get_by_label("Trail value")).to_have_count(0)
    expect(shown_row.get_by_label("Speed value")).to_have_value("0.5")
    # The box costs the track its width.
    plain_track = box(plain_row.locator("[data-leika-slider]"))
    assert plain_track["width"] > box(shown_row.locator("[data-leika-slider]"))["width"] + 40
    plain.show_value = True
    expect(plain_row.get_by_label("Trail value")).to_have_value("0.5")


def test_a_typed_number_commits_as_typed_within_its_range(gui, leika_page):
    """A typed number is sent as typed, whatever the step; one outside the
    range stays a draft marked invalid, and leaving the field shows the value
    again. Fields show 15 significant digits."""
    rate = gui.add_number("Learning rate", initial_value=3e-4)
    tiny = gui.add_slider("Tiny", 5e-8, min=1e-8, max=1e-6, step=1e-8, show_value=True)
    frequency = gui.add_number("Frequency", initial_value=1.2, min=0.2, max=3.0, step=0.05)
    offset = gui.add_vector("Offset", (0.0, 0.0), min=(-1.0, -1.0), max=(1.0, 1.0))
    gui.add_number("Sum", initial_value=0.1 + 0.2)

    find_gui_input(leika_page, "Learning rate").fill("2.5e-5")
    wait_until(lambda: rate.value == 2.5e-5)
    find_gui_row(leika_page, "Tiny").get_by_label("Tiny value").fill("3e-8")
    wait_until(lambda: tiny.value == 3e-8)
    expect(find_gui_input(leika_page, "Sum")).to_have_value("0.3")
    # The ends of a slider's range, to 6 significant digits.
    expect(find_gui_row(leika_page, "Tiny").locator("[data-leika-slider-mark-label]")).to_have_text(
        ["1e-8", "0.000001"]
    )

    for field, typed, handle, kept, shown in (
        (find_gui_input(leika_page, "Frequency"), "7", frequency, 1.2, "1.2"),
        (find_gui_row(leika_page, "Offset").locator("input").first, "5", offset, (0.0, 0.0), "0"),
    ):
        field.fill(typed)
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(field).to_have_value(typed)
        field.blur()
        expect(field).to_have_value(shown)
        expect(field).not_to_have_attribute("aria-invalid", "true")
        assert handle.value == kept


def test_a_number_too_long_for_its_box_rounds_rather_than_being_cut_off(gui, leika_page):
    """A field or slider end label too narrow for its number shows fewer
    digits after the point, or exponent notation, rather than cutting digits
    off; a whole number a browser holds exactly shows every digit where it
    fits; a focused field shows the whole value, as typed."""
    gui.add_number("Seed", 2**53 - 1)
    gui.add_slider("Delay", 0, min=-1_000_000_000, max=1_000_000_000, step=1, show_value=True)
    gui.add_slider("Tolerance", 1e-6, min=1e-9, max=1e-3, step=1e-9, show_value=True)
    gui.add_vector("Position", (1e9, -1e-9, 123_456.789))
    fits = "e => e.scrollWidth <= e.clientWidth"

    expect(find_gui_input(leika_page, "Seed")).to_have_value("9007199254740991")
    delay = find_gui_row(leika_page, "Delay").locator("[data-leika-slider-mark-label]")
    expect(delay).to_have_text(["-1e9", "1e9"])
    tolerance = find_gui_row(leika_page, "Tolerance")
    expect(tolerance.get_by_label("Tolerance value")).to_have_value("1e-6")
    position = find_gui_row(leika_page, "Position").locator("input")
    expect(position.first).to_have_value("1e9")
    rounded = position.last.input_value()  # Such as 123457 or 1.2e5.
    assert rounded != "123456.789" and float(rounded) == pytest.approx(123_456.789, rel=0.05)
    for label in ("Seed", "Delay", "Tolerance", "Position"):
        row = find_gui_row(leika_page, label)
        texts = row.locator("input[type=number], [data-leika-slider-mark-label]")
        assert all(texts.nth(i).evaluate(fits) for i in range(texts.count())), label

    position.last.focus()
    expect(position.last).to_have_value("123456.789")
    position.last.blur()
    expect(position.last).to_have_value(rounded)


def test_a_number_being_typed_commits_when_the_typing_stops(gui, leika_page):
    """Typing 15 into a field of 0 to 10 sends nothing, not even the 1 on the
    way: typed text commits once typing pauses, on Enter, or on leaving the
    field. The arrow keys commit each step at once."""
    count = gui.add_number("Count", initial_value=5, min=0, max=10, step=1)
    sent: list[float] = []
    count.on_update(lambda event: sent.append(event.target.value))
    with gui.add_form(mini=True) as form:
        level = gui.add_number("Level", initial_value=1, min=0, max=10, step=1)
    submitted: list[float] = []
    form.on_submit(lambda _: submitted.append(level.value))

    field = find_gui_input(leika_page, "Count")
    field.fill("")
    field.press_sequentially("15")
    expect(field).to_have_attribute("aria-invalid", "true")
    leika_page.wait_for_timeout(1_000)
    assert sent == []
    field.press("Backspace")
    wait_until(lambda: sent == [1])
    field.press("ArrowUp")
    wait_until(lambda: sent == [1, 2], timeout=0.3)
    field.press_sequentially("0")
    field.blur()
    expect(field).to_have_value("2")
    field.fill("7")
    field.blur()
    wait_until(lambda: sent == [1, 2, 7], timeout=0.3)

    # Enter commits the field before its form sends.
    field = find_gui_input(leika_page, "Level")
    field.fill("")
    field.press_sequentially("8")
    field.press("Enter")
    wait_until(lambda: submitted == [8])


def test_the_wheel_over_a_focused_number_field_scrolls_rather_than_steps(gui, leika_page):
    frequency = gui.add_number("Frequency", initial_value=1.2, step=0.05)
    field = find_gui_input(leika_page, "Frequency")
    field.focus()
    leika_page.mouse.move(*center(field))
    leika_page.mouse.wheel(0, 100)
    leika_page.wait_for_timeout(300)
    expect(field).to_have_value("1.2")
    assert frequency.value == 1.2


def test_a_button_held_by_pointer_or_key_repeats_until_released(gui, leika_page):
    button = gui.add_button("Jog")
    holds: list[float] = []
    button.on_hold(lambda event: holds.append(time.monotonic()), callback_hz=20)
    target = leika_page.get_by_role("button", name="Jog")

    def released_after(hold) -> None:
        holds.clear()
        hold()
        wait_until(lambda: len(holds) >= 3)
        leika_page.wait_for_timeout(200)  # Calls already sent still land.
        count = len(holds)
        leika_page.wait_for_timeout(300)
        assert len(holds) == count

    def pointer() -> None:
        target.hover()
        leika_page.mouse.down()
        leika_page.wait_for_timeout(400)
        leika_page.mouse.up()

    def key(name: str):
        def press() -> None:
            target.focus()
            leika_page.keyboard.down(name)
            leika_page.wait_for_timeout(400)
            leika_page.keyboard.up(name)

        return press

    for hold in (pointer, key("Space"), key("Enter")):
        released_after(hold)

    # A press released outside the button holds until then, but does not click.
    clicks: list[bool] = []
    button.on_click(lambda event: clicks.append(True))

    def released_outside() -> None:
        target.hover()
        leika_page.mouse.down()
        leika_page.wait_for_timeout(400)
        leika_page.mouse.move(5, 5)
        leika_page.mouse.up()

    released_after(released_outside)
    assert clicks == []
    target.click()
    wait_until(lambda: clicks == [True])


def test_a_held_enter_presses_a_button_once(gui, leika_page):
    """Enter repeats while held; only a hold button acts on the repeats, by
    holding, and every button, popout triggers too, is pressed once."""
    plain = gui.add_button("Plain")
    jog = gui.add_button("Jog")
    with gui.add_folder("Extras", popup=True):
        gui.add_checkbox("Inside", True)
    clicks: dict[str, int] = {"Plain": 0, "Jog": 0}
    holds: list[float] = []
    plain.on_click(lambda event: clicks.__setitem__("Plain", clicks["Plain"] + 1))
    jog.on_click(lambda event: clicks.__setitem__("Jog", clicks["Jog"] + 1))
    jog.on_hold(lambda event: holds.append(time.monotonic()), callback_hz=20)

    def hold_enter(target: Locator) -> None:
        target.focus()
        # Each press of a key already down is a repeat, as a held key sends.
        for _ in range(13):
            leika_page.keyboard.down("Enter")
            leika_page.wait_for_timeout(30)
        leika_page.keyboard.up("Enter")
        leika_page.wait_for_timeout(300)

    for name in ("Plain", "Jog"):
        hold_enter(leika_page.get_by_role("button", name=name, exact=True))
    wait_until(lambda: clicks == {"Plain": 1, "Jog": 1})
    assert len(holds) >= 3
    leika_page.wait_for_timeout(200)
    assert clicks == {"Plain": 1, "Jog": 1}
    hold_enter(leika_page.locator("[data-leika-popup-trigger]"))
    expect(leika_page.locator("[data-leika-popup-popover]")).to_be_visible()


def test_controls_are_named_and_described_for_assistive_technology(gui, leika_page):
    """Every field has a name that says what it holds, a row's hint is its
    description, and a row whose label cannot name its control names the row."""
    page = leika_page
    gui.add_checkbox("Animate", True, hint="Animate the scene")
    gui.add_number("Frequency", 1.2, hint="In hertz")
    gui.add_vector("Position", (0.0, 0.0, 0.0), hint="World space")
    speed = gui.add_slider(
        "Speed",
        1,
        min=0,
        max=2,
        step=1,
        marks=((0, "slow"), (2, "fast")),
        show_value=True,
        hint="Playback speed",
    )
    gui.add_button("Go", label="Run", hint="Starts the run")
    gui.add_button("Unlabeled", hint="Runs alone")
    gui.add_upload_button("Import", icon=leika.Icon.UPLOAD)
    gui.add_button(("Start", "Stop"), label="Capture", hint="Records frames")
    with gui.add_folder("Render options", popup=True):
        gui.add_checkbox("Show axes", True)
    with gui.add_form(mini=True):
        gui.add_text("Search", "")
    gui.add_list("To do", (("Sweep gain", True), ""), mark="check")
    gui.add_color("Tint", (20, 90, 210, 45), hint="Overlay color")
    gui.add_dropdown("Quality", ("Draft", "Final"), hint="Trades speed for detail")
    gui.add_dropdown("Camera", ("Front", "Side"), searchable=True, hint="Names the view")
    gui.add_text("Title", "Untitled", hint="Shown above the plot")
    gui.add_text("Notes", "", multiline=True, hint="Kept with the run")
    gui.add_multi_slider("Band", (2, 8), min=0, max=10, step=1, hint="Passes these")
    gui.add_upload_button("Load", label="Mesh", hint="An OBJ file")
    gui.add_upload_button("Attach", hint="Any file")
    gui.add_toggle(("Grid", "Axes"), multiple=True, label="Overlays", hint="Drawn on top")
    gui.add_text("Status", "Ready", editable=False, hint="Updated each frame")
    gui.add_list("Steps", ("Mix", "Bake"), hint="In order")

    expect(page.get_by_role("checkbox", name="Animate")).to_have_accessible_description(
        "Animate the scene"
    )
    for name, hint in (
        ("Tint", "Overlay color"),
        ("Quality", "Trades speed for detail"),
        ("Camera", "Names the view"),
        ("Title", "Shown above the plot"),
        ("Notes", "Kept with the run"),
    ):
        expect(page.get_by_label(name, exact=True)).to_have_accessible_description(hint)
    expect(page.get_by_role("spinbutton", name="Frequency")).to_have_accessible_description(
        "In hertz"
    )
    for axis in "xyz":
        field = page.get_by_role("spinbutton", name=f"Position {axis}", exact=True)
        expect(field).to_have_accessible_description("World space")
    thumb = page.get_by_role("slider", name="Speed", exact=True)
    expect(thumb).to_have_accessible_description("Playback speed")
    expect(page.get_by_role("spinbutton", name="Speed value")).to_have_accessible_description(
        "Playback speed"
    )
    band = find_gui_row(page, "Band").get_by_role("slider")
    expect(band).to_have_count(2)
    for index in range(2):
        expect(band.nth(index)).to_have_accessible_description("Passes these")
    # A value at a mark reads as the mark's label, and any other as itself.
    assert thumb.get_attribute("aria-valuetext") is None
    speed.value = 2
    expect(thumb).to_have_attribute("aria-valuetext", "fast")
    # Its row label, like every other, takes the keyboard to the control.
    find_gui_row(page, "Speed").locator("label").click()
    expect(thumb).to_be_focused()
    for button, hint in (("Unlabeled", "Runs alone"), ("Attach", "Any file")):
        expect(page.get_by_role("button", name=button, exact=True)).to_have_accessible_description(
            hint
        )
    for row, hint in (
        ("Run", "Starts the run"),
        ("Capture", "Records frames"),
        ("Mesh", "An OBJ file"),
        ("Overlays", "Drawn on top"),
        ("Status", "Updated each frame"),
        ("Steps", "In order"),
    ):
        group = page.get_by_role("group", name=row, exact=True)
        expect(group).to_have_accessible_description(hint)
    expect(page.get_by_role("group", name="Run", exact=True).get_by_role("button")).to_have_text(
        "Go"
    )
    expect(
        page.get_by_role("group", name="Render options", exact=True).get_by_role("button")
    ).to_have_accessible_name("Open popup")
    expect(page.locator("[data-leika-form-send]")).to_have_accessible_name("Send Search")
    # A server icon is decoration beside the button's text.
    expect(
        page.get_by_role("button", name="Import", exact=True).locator("[data-icon]")
    ).to_have_attribute("aria-hidden", "true")
    # Checklist marks read their entry, as radio marks do.
    marks = page.locator("[data-leika-list-mark]")
    expect(marks.nth(0)).to_have_accessible_name("Sweep gain")
    expect(marks.nth(1)).to_have_accessible_name("Option 2")

    find_gui_row(page, "Tint").locator("[data-leika-color-trigger]").click()
    popover = page.locator("[data-leika-color-popover]:visible")
    expect(popover).to_have_accessible_description(
        "Choose a color by saturation, brightness, hue and opacity."
    )
    area = popover.get_by_role("slider", name="Saturation and brightness")
    expect(area).to_have_attribute(
        "aria-valuetext", re.compile(r"^Saturation \d+%, brightness \d+%$")
    )
    before = area.get_attribute("aria-valuetext")
    area.focus()
    area.press("ArrowLeft")
    expect(area).not_to_have_attribute("aria-valuetext", before)
    names = {
        "HEX": ["Hex color"],
        "RGB": ["Red", "Green", "Blue"],
        "CSS": ["CSS color"],
        "HSL": ["Hue", "Saturation", "Lightness"],
    }
    for format, channels in names.items():
        popover.locator("[data-leika-color-format]").click()
        page.get_by_role("option", name=format).click()
        for channel in channels:
            expect(popover.get_by_role("textbox", name=channel, exact=True)).to_have_count(1)


def test_command_palette_opens_from_the_header_and_keyboard(gui, leika_page):
    """The header offers the palette once the page has commands, without
    folding the panel; Mod+K opens it with fuzzy search, Enter runs the
    selected command and Escape closes it."""
    trigger = leika_page.get_by_test_id("control-panel").locator(
        "[data-leika-command-palette-trigger]"
    )
    expect(trigger).to_have_count(0)
    triggered: list[str] = []
    gui.add_command(
        "Export workspace", lambda: triggered.append("export"), description="Save all visible panes"
    )
    gui.add_command(
        "Reset layout",
        lambda: triggered.append("reset"),
        description="Restore the default pane arrangement",
    )

    expect(trigger).to_have_attribute("aria-label", "Command palette")
    trigger.click()
    palette = leika_page.locator("[data-leika-command-palette]")
    expect(palette).to_contain_text("Reset layout")
    # Each description reads under its label, quieter.
    reset = palette.locator("[data-leika-command-action]", has_text="Reset layout")
    description = reset.locator("[data-leika-command-description]")
    expect(description).to_have_text("Restore the default pane arrangement")
    assert box(description)["y"] >= box(reset.get_by_text("Reset layout", exact=True))["y"] + 8
    expect(leika_page.locator("[data-leika-collapsed]")).to_have_count(0)
    leika_page.keyboard.press("Escape")
    expect(palette).to_have_count(0)

    leika_page.keyboard.press("Control+K")
    search = palette.get_by_role("combobox", name="Search commands")
    expect(search).to_be_focused()
    search.fill("export workspce")
    actions = palette.locator("[data-leika-command-list] [data-leika-command-action]")
    expect(actions.filter(has_text="Export workspace")).to_have_attribute("aria-selected", "true")
    expect(actions.filter(has_text="Reset layout")).to_have_count(0)
    search.press("Enter")
    expect(palette).to_have_count(0)
    wait_until(lambda: triggered == ["export"])

    leika_page.keyboard.press("Control+K")
    expect(palette.get_by_role("combobox", name="Search commands")).to_have_value("")


def test_visibility_toggles_uniformly_across_element_kinds(gui, leika_page):
    page = leika_page
    folder = gui.add_folder("Group")
    with folder:
        gui.add_text("Nested", initial_value="inside")
    handles = [
        folder,
        gui.add_slider("Gain", min=0.0, max=1.0, step=0.1, initial_value=0.5),
        gui.add_text(None, "## Heading", editable=False, markdown=True, multiline=True),
        gui.add_image(np.zeros((8, 12, 3), dtype=np.uint8), label="Preview"),
        gui.add_button("Hidden action", visible=False),
        gui.add_upload_button("Hidden import", visible=False),
    ]
    shown = (
        find_gui_row(page, "Nested"),
        find_gui_row(page, "Gain"),
        page.get_by_role("heading", name="Heading"),
        page.locator('[data-slot="field-label"]', has_text="Preview"),
        page.get_by_role("button", name="Hidden action"),
        page.get_by_role("button", name="Hidden import"),
    )
    expect(shown[0]).to_be_visible(timeout=15_000)
    for hidden in shown[-2:]:
        expect(hidden).to_be_hidden()
    for visible in (True, False, True):
        for handle in handles:
            handle.visible = visible
        for locator in shown:
            if visible:
                expect(locator).to_be_visible()
            else:
                expect(locator).to_be_hidden()


# Counts, per copy of a labeled image, the samples where it was not the
# original node and the times its source changed.
WATCH_IMAGE_CONTINUITY = """label => new Promise(resolve => {
    const copies = () => {
        const images = [...document.querySelectorAll("img")].filter(i => i.alt === label);
        return {
            inline: images.find(i => i.closest('[role="dialog"]') === null),
            expanded: images.find(i => i.closest('[role="dialog"]') !== null),
        };
    };
    const seen = {};
    for (const [kind, node] of Object.entries(copies())) {
        seen[kind] = {node, source: node.src, missing: 0, replacements: 0};
    }
    const inspect = () => {
        const current = copies();
        for (const [kind, copy] of Object.entries(seen)) {
            if (current[kind] !== copy.node) {
                copy.missing += 1;
                continue;
            }
            if (copy.node.src !== copy.source) copy.replacements += 1;
            copy.source = copy.node.src;
        }
    };
    const observer = new MutationObserver(inspect);
    observer.observe(document.body, {
        attributes: true, attributeFilter: ["src"], childList: true, subtree: true,
    });
    const sampler = setInterval(inspect, 4);
    setTimeout(() => {
        clearInterval(sampler);
        observer.disconnect();
        inspect();
        resolve(Object.fromEntries(Object.entries(seen).map(
            ([kind, {missing, replacements}]) => [kind, {missing, replacements}],
        )));
    }, 1200);
})"""


def test_an_image_reserves_its_shape_before_it_decodes(gui, leika_page):
    """The panel image carries its pixel size, so rows below it keep their
    place while it decodes, and follows a replacement of another shape."""
    image = gui.add_image(np.zeros((20, 30, 3), dtype=np.uint8), label="Frame")
    inline = leika_page.locator('[data-leika-gui-container] img[alt="Frame"]')
    expect(inline).to_be_visible(timeout=15_000)

    def reserved() -> list[str]:
        return inline.evaluate(
            "img => [img.getAttribute('width'), img.getAttribute('height'),"
            " getComputedStyle(img).aspectRatio]"
        )

    assert reserved() == ["30", "20", "auto 30 / 20"]
    image.image = np.zeros((40, 10, 3), dtype=np.uint8)
    expect(inline).to_have_attribute("width", "10")
    assert reserved() == ["10", "40", "auto 10 / 40"]


def test_live_image_keeps_last_frame_mounted_during_replacements(gui, leika_page):
    image = gui.add_image(np.zeros((18, 24, 3), dtype=np.uint8), label="Live preview", format="png")
    inline_image = leika_page.locator('[data-leika-gui-container] img[alt="Live preview"]')
    expect(inline_image).to_be_visible(timeout=15_000)
    leika_page.get_by_role("button", name="Expand image").click()
    viewer = leika_page.get_by_role("dialog", name="Live preview", exact=True)
    expanded_image = viewer.get_by_role("img", name="Live preview", exact=True)
    expect(expanded_image).to_be_visible()
    for node, name in ((inline_image, "inline"), (expanded_image, "expanded")):
        node.evaluate("(element, name) => { element.dataset.identity = name; }", name)
    update_errors: list[BaseException] = []

    def publish_frames() -> None:
        try:
            time.sleep(0.15)
            for index in range(24):
                image.image = np.full((18, 24, 3), (index * 11) % 256, dtype=np.uint8)
                time.sleep(0.025)
        except BaseException as error:
            update_errors.append(error)

    producer = threading.Thread(target=publish_frames, daemon=True)
    producer.start()
    continuity = leika_page.evaluate(WATCH_IMAGE_CONTINUITY, "Live preview")
    producer.join(timeout=2.0)
    assert not producer.is_alive()
    assert update_errors == []
    for kind in ("inline", "expanded"):
        assert continuity[kind]["replacements"] > 0, continuity
        assert continuity[kind]["missing"] == 0, continuity
    # The same nodes still show the image once the frames stop.
    expect(inline_image).to_have_attribute("data-identity", "inline")
    expect(expanded_image).to_have_attribute("data-identity", "expanded")


# Plotly.react behind a switch: "pass" through, "reject" at once, or "hold"
# the render until the test rejects it.
CONTROL_PLOTLY = """() => {
  const plotly = window.Plotly, react = plotly.react, purge = plotly.purge;
  const test = (window.plotlyTest = {mode: "pass", calls: 0, purges: 0, reject: null});
  plotly.react = (...args) => {
    test.calls += 1;
    if (test.mode === "pass") return react.apply(plotly, args);
    if (test.mode === "reject") return Promise.reject(new Error("expected Plotly test rejection"));
    return new Promise((_resolve, reject) => { test.reject = reject; });
  };
  plotly.purge = node => { test.purges += 1; return purge.call(plotly, node); };
}"""


@pytest.mark.plotly
def test_a_plot_without_its_own_margins_gets_compact_ones(gui, leika_page):
    """Plotly's default margins would leave a panel plot mostly margin; a
    figure's own margins stand."""
    go = pytest.importorskip("plotly.graph_objects")
    gui.add_plotly(go.Figure(go.Scatter(y=[0, 300, 100])), aspect=1.4)
    own = go.Figure(go.Scatter(y=[0, 300, 100]))
    own.update_layout(margin={"l": 60, "r": 60, "t": 60, "b": 60})
    gui.add_plotly(own, aspect=1.4)

    plots = leika_page.locator(".js-plotly-plot")
    expect(plots).to_have_count(2, timeout=15_000)
    leika_page.wait_for_function(
        "() => [...document.querySelectorAll('.js-plotly-plot')].every(p => p._fullLayout?._size)"
    )
    margins = plots.evaluate_all(
        "plots => plots.map(p => { const {l, r, t, b} = p._fullLayout._size;"
        " return [l, r, t, b].map(Math.round); })"
    )
    assert margins == [[48, 16, 40, 40], [60, 60, 60, 60]]


def test_images_and_plots_share_their_expand_chrome_and_plotly_failures_recover(gui, leika_page):
    """Both expand through the same control into a preview titled the same
    way; an image's stacked label is typographically a row label, and a
    chart's `aspect` is width over height."""
    go = pytest.importorskip("plotly.graph_objects")
    page = leika_page
    gui.add_slider("Threshold", min=0.0, max=1.0, step=0.1, initial_value=0.5)
    gui.add_image(np.zeros((20, 30, 3), dtype=np.uint8), label="Preview")
    figure = go.Figure(data=[go.Scatter(x=[0, 1, 2], y=[0, 1, 0])])
    figure.update_layout(margin={"l": 0, "r": 0, "t": 0, "b": 0})
    handle = gui.add_plotly(figure, aspect=2.0, config={"staticPlot": True})

    plot = page.locator(".js-plotly-plot")
    expect(plot).to_be_visible(timeout=15_000)
    bounds = box(plot)
    assert bounds["width"] / bounds["height"] == pytest.approx(2.0, rel=0.15)

    def style(locator: Locator, *properties: str) -> dict[str, str]:
        return locator.evaluate(
            "(el, properties) => Object.fromEntries("
            "properties.map(p => [p, getComputedStyle(el)[p]]))",
            list(properties),
        )

    image_button = page.get_by_role("button", name="Expand image")
    plot_button = page.get_by_role("button", name="Expand plot")
    for button in (image_button, plot_button):
        expect(button).to_be_attached(timeout=15_000)
    chrome = ("width", "height", "position")
    assert style(image_button, *chrome) == style(plot_button, *chrome)
    icon = ("width", "height")
    assert style(image_button.locator("svg"), *icon) == style(plot_button.locator("svg"), *icon)
    typography = ("fontSize", "fontWeight", "color", "lineHeight")
    row_label = find_gui_row(page, "Threshold").locator('[data-slot="field-label"]')
    image_label = page.locator('[data-slot="field-label"]', has_text="Preview")
    assert style(image_label, *typography) == style(row_label, *typography)

    # Chrome, not content: hidden until the pointer arrives.
    assert image_button.evaluate("el => getComputedStyle(el).opacity") == "0"
    page.get_by_role("img").first.hover()
    expect(image_button).to_be_visible()

    title = page.locator('[data-slot="dialog-title"]')
    viewer = page.locator('[data-slot="dialog-content"]')
    titles = []
    for button, name in ((image_button, "Preview"), (plot_button, "Plot")):
        button.click()
        expect(viewer).to_be_visible()
        assert_dialog_on_top(viewer)
        # Visible, not merely present: `sr-only` would still have the text.
        expect(title).to_be_visible()
        expect(title).to_have_text(name)
        titles.append(style(title, *typography, "position"))
        page.keyboard.press("Escape")
        expect(title).to_have_count(0)
    assert titles[0] == titles[1], titles

    page.evaluate(CONTROL_PLOTLY)

    def plotly_mode(mode: str) -> None:
        page.evaluate("mode => Object.assign(plotlyTest, {mode, purges: 0, reject: null})", mode)

    plotly_mode("reject")
    handle.figure = go.Figure(go.Bar(y=[2, 3, 1]))
    render_error = page.get_by_role("status").filter(has_text="Plotly failed to render.")
    expect(render_error).to_have_text(
        "Plotly failed to render. See the browser console for details."
    )
    expect(render_error).to_be_visible()
    plotly_mode("pass")
    handle.figure = go.Figure(go.Scatter(y=[3, 1, 2]))
    expect(render_error).to_have_count(0)
    expect(plot).to_be_visible(timeout=10_000)

    # A figure sent during a render waits for it, so the superseded render's
    # late rejection cannot cover the newer valid figure, which then draws.
    plotly_mode("hold")
    handle.figure = go.Figure(go.Bar(y=[2, 1, 3]))
    page.wait_for_function("() => typeof plotlyTest.reject === 'function'")
    stale_reject = page.evaluate_handle("() => plotlyTest.reject")
    plotly_mode("pass")
    calls = page.evaluate("() => plotlyTest.calls")
    handle.figure = go.Figure(go.Bar(y=[3, 2, 1]))
    page.wait_for_timeout(200)
    assert page.evaluate("() => plotlyTest.calls") == calls
    stale_reject.evaluate("reject => reject(new Error('superseded Plotly test rejection'))")
    page.wait_for_function("calls => plotlyTest.calls > calls", arg=calls)
    expect(plot.locator(".barlayer .trace")).to_have_count(1)
    expect(render_error).to_have_count(0)
    expect(plot).to_be_visible()

    # A render still pending at removal is purged by cleanup, and its later
    # rejection is handled without setting state after unmount.
    plotly_mode("hold")
    handle.figure = go.Figure(go.Bar(y=[1, 3, 2]))
    page.wait_for_function("() => typeof plotlyTest.reject === 'function'")
    handle.remove()
    expect(plot_button).to_have_count(0)
    page.wait_for_function("() => plotlyTest.purges > 0")
    page.evaluate("() => plotlyTest.reject(new Error('late Plotly test rejection'))")
    page.wait_for_timeout(50)


@pytest.mark.plotly
def test_a_plot_with_an_aspect_holds_its_height_when_its_page_first_shows(leika_server, page):
    """Measured only once shown, a plot on a hidden page already takes its
    height from `aspect`, so the rows below it stay put while it draws."""
    go = pytest.importorskip("plotly.graph_objects")
    second = leika_server.pages.add("Second", page_id="second")
    second.gui.add_plotly(go.Figure(go.Bar(y=[3, 1, 2])), aspect=1.4)
    second.gui.add_slider("Below", min=0, max=10, step=1, initial_value=3)
    page.goto(leika_server.url)
    menu = page.locator("[data-leika-page-menu]")
    expect(menu).to_be_visible(timeout=15_000)

    record_frames(
        page,
        """() => {
          const row = [...document.querySelectorAll('[data-leika-gui-row]')]
            .find(row => row.textContent.includes('Below'));
          return row && row.offsetParent ? row.getBoundingClientRect().top : null;
        }""",
    )
    menu.click()
    page.get_by_role("option", name="Second", exact=True).click()
    expect(page.locator("[data-testid=control-panel] .js-plotly-plot")).to_be_visible(
        timeout=15_000
    )
    page.wait_for_timeout(200)
    tops = [top for top in recorded_frames(page) if top is not None]
    assert tops and max(tops) - min(tops) < 0.5, tops


@pytest.mark.parametrize("searchable", [False, True])
def test_dropdown_menus_widen_to_their_longest_option_and_refresh_on_open(
    searchable, gui, leika_page, tmp_path
):
    """An open menu is as wide as its trigger rule or its longest option, up
    to 32rem; a longer option keeps its ellipsis. The rule is the trigger's
    width (at least 9rem), plus 1.75rem for a Combobox, which also keeps its
    width while the filter hides the long option."""
    page = leika_page
    medium = "a_moderately_long_option_name_for_menus"
    long = " ".join(["A deliberately long option name"] * 5)
    gui.add_dropdown("Few", options=("Alpha", "Beta"), searchable=searchable)
    gui.add_dropdown("Mid", options=("Short", medium), searchable=searchable)
    gui.add_dropdown("Wide", options=("Short", long), searchable=searchable)
    # Closed Select menus stay mounted, so the open one is the one measured.
    slot = "combobox" if searchable else "select"
    popup = page.locator(f'[data-slot="{slot}-content"][data-open]')
    margin = 28 if searchable else 0
    viewport_width = page.viewport_size["width"]

    def menu_box() -> dict[str, float]:
        # The popup zooms in, so read its positioner's rect and its layout width.
        return popup.evaluate(
            """element => {
              const {left, right} = element.parentElement.getBoundingClientRect();
              return {left, right, width: element.offsetWidth};
            }"""
        )

    def open_menu(label: str) -> tuple[float, dict[str, float]]:
        trigger = find_gui_row(page, label).get_by_role("combobox")
        trigger_width = box(trigger)["width"]
        trigger.click()
        expect(popup).to_be_visible()
        bounds = menu_box()
        # Near the right-docked panel's edge, the menu grows leftward instead.
        assert 0 <= bounds["left"] and bounds["right"] <= viewport_width
        return max(trigger_width, 144) + margin, bounds

    def close_menu() -> None:
        page.keyboard.press("Escape")
        expect(popup).to_be_hidden()

    def overflows(option: str) -> bool:
        surface = page.get_by_role("option", name=option, exact=True)
        return surface.locator("[data-leika-hover-scroll]").evaluate(
            "element => element.hasAttribute('data-leika-hover-scroll-overflow')"
        )

    trigger_rule, bounds = open_menu("Few")
    assert bounds["width"] == pytest.approx(trigger_rule, abs=1)
    close_menu()

    trigger_rule, bounds = open_menu("Mid")
    assert trigger_rule + 40 < bounds["width"] < 512
    assert not overflows(medium)
    if searchable:
        page.keyboard.type("Sho")
        expect(page.get_by_role("option", name=medium, exact=True)).to_have_count(0)
        assert menu_box()["width"] == pytest.approx(bounds["width"], abs=1)
    close_menu()

    _, bounds = open_menu("Wide")
    assert bounds["width"] == pytest.approx(512, abs=1)
    assert overflows(long)
    close_menu()

    # `on_open` can refresh the options before the menu shows them.
    (tmp_path / "first").touch()
    dropdown = gui.add_dropdown("Files", ("first",), searchable=searchable)
    opened, selected = [], []

    @dropdown.on_open
    async def refresh(event):
        opened.append((event.client_id, event.value))
        dropdown.options = sorted(path.name for path in tmp_path.iterdir())

    dropdown.on_update(lambda event: selected.append(event.value))
    trigger = find_gui_row(page, "Files").locator(f'[data-slot="{slot}-trigger"]')
    (tmp_path / "second").touch()
    trigger.click()
    second = page.get_by_role("option", name="second", exact=True)
    expect(second).to_be_visible()
    assert dropdown.value == "first" and selected == []
    second.click()
    wait_until(lambda: selected == ["second"])
    assert len(opened) == 1 and opened[0][1] == "first"

    (tmp_path / "first").unlink()
    (tmp_path / "third").touch()
    trigger.focus()
    trigger.press("ArrowDown")
    expect(page.get_by_role("option", name="third", exact=True)).to_be_visible()
    expect(page.get_by_role("option", name="first", exact=True)).to_have_count(0)
    assert dropdown.value == "second" and selected == ["second"]
    assert len(opened) == 2 and opened[1][1] == "second"
    page.keyboard.press("Escape")


def test_a_searchable_dropdown_searches_as_it_opens_and_enter_picks_the_first_match(
    gui, leika_page
):
    """Keys typed before the opening popup's search has focus are the search's,
    and its first match is highlighted, so Enter picks it. Typed at the closed
    trigger, they open the search rather than choose, and highlight its first
    match as typing in it does."""
    camera = gui.add_dropdown("Camera", ("front", "side left", "side right"), searchable=True)
    trigger = leika_page.get_by_role("combobox", name="Camera")
    trigger.click()
    leika_page.keyboard.type("side")
    search = leika_page.get_by_role("combobox", name="Search options")
    expect(search).to_be_focused()
    expect(search).to_have_value("side")
    leika_page.keyboard.press("Enter")
    wait_until(lambda: camera.value == "side left")

    expect(trigger).to_be_focused()
    leika_page.keyboard.type("f")
    expect(search).to_be_focused()
    expect(search).to_have_value("f")
    assert camera.value == "side left"
    leika_page.keyboard.press("Enter")
    wait_until(lambda: camera.value == "front")


def test_a_toggle_row_holds_one_or_many(gui, leika_page):
    """A row is one choice by default, or several with `multiple`; the value
    is the tuple of what is on."""
    one = gui.add_toggle(("Bold", "Italic"), label="One", initial_value="Bold")
    many = gui.add_toggle(("Grid", "Axes"), label="Many", multiple=True)
    clearable = gui.add_toggle(
        ("Bold", "Italic"), label="Clearable", initial_value="Bold", required=False
    )

    one_row = find_gui_row(leika_page, "One").locator("[data-leika-toggle]")
    many_row = find_gui_row(leika_page, "Many").locator("[data-leika-toggle]")
    expect(one_row.first).to_have_attribute("aria-pressed", "true")
    one_row.nth(1).click()
    wait_until(lambda: one.value == ("Italic",))
    expect(one_row.first).to_have_attribute("aria-pressed", "false")

    # Several accumulate in declaration order, however they were clicked.
    many_row.nth(1).click()
    wait_until(lambda: many.value == ("Axes",))
    many_row.nth(0).click()
    wait_until(lambda: many.value == ("Grid", "Axes"))

    # Required by default, so pressing the one that is on is refused without a
    # round trip; made optional, the same press clears the row.
    one_row.nth(1).click()
    leika_page.wait_for_timeout(300)
    assert one.value == ("Italic",)
    expect(one_row.nth(1)).to_have_attribute("aria-pressed", "true")
    clearable_row = find_gui_row(leika_page, "Clearable").locator("[data-leika-toggle]")
    clearable_row.nth(0).click()
    wait_until(lambda: clearable.value == ())
    expect(clearable_row.nth(0)).to_have_attribute("aria-pressed", "false")


def test_rows_given_new_options_keep_one_color_for_all_and_stay_apart(gui, leika_page):
    toggles = gui.add_toggle(("A", "B"), label="Toggles", color="inverse")
    buttons = gui.add_button(("A", "B"), label="Buttons", color="inverse")
    toggles.options = ("A", "B", "C")
    buttons.options = ("A", "B", "C")
    for label, item in (("Toggles", "[data-leika-toggle]"), ("Buttons", "[data-leika-button]")):
        row = find_gui_row(leika_page, label).locator(item)
        expect(row).to_have_count(3)
        for index in range(3):
            expect(row.nth(index)).to_have_attribute("data-leika-button-color", "inverse")
        # Every option is its own control, apart from its neighbors.
        for index in range(2):
            left, right = box(row.nth(index)), box(row.nth(index + 1))
            assert right["x"] - (left["x"] + left["width"]) >= 3.5, label
    find_gui_row(leika_page, "Toggles").locator("[data-leika-toggle]").nth(2).click()
    wait_until(lambda: toggles.value == ("C",))


def test_a_multiline_text_input_keeps_its_height_and_scrolls_its_own_text(gui, leika_page):
    """Sized to its content, a pasted page once made a 2618px box that pushed
    the controls below it off screen."""
    gui.add_text("Note", "", multiline=True, rows=3)
    gui.add_text("Body", "", multiline=True, rows=8)
    gui.add_button("Run")

    note = find_gui_row(leika_page, "Note").locator("textarea")
    body = find_gui_row(leika_page, "Body").locator("textarea")
    expect(note).to_be_visible()
    short = box(note)
    assert (box(body)["height"] - short["height"]) / 5 > 4
    run = box(leika_page.get_by_role("button", name="Run"))

    note.fill("\n".join(f"line {n}" for n in range(200)))
    expect(note).to_have_value(re.compile("line 199"))
    assert abs(box(note)["height"] - short["height"]) < 1.0
    assert abs(box(leika_page.get_by_role("button", name="Run"))["y"] - run["y"]) < 1.0
    assert note.evaluate("el => el.scrollHeight > el.clientHeight + 1") is True


def showing_controls(page: Page) -> list[str]:
    """The entries whose grip and remove are painted. They stay in the tree
    for the keyboard, so this reads opacity rather than markup."""
    return page.locator("[data-leika-list-item]").evaluate_all(
        """rows => rows
            .filter((row) => getComputedStyle(
                row.querySelector("[data-leika-list-controls]")).opacity === "1")
            .map((row) => row.querySelector("[data-leika-list-entry]").value)"""
    )


def rows_at_rest(page: Page) -> bool:
    return page.locator("[data-leika-list-item]").evaluate_all(
        "rows => rows.every(row => getComputedStyle(row).transform === 'none')"
    )


def test_a_list_is_edited_added_to_removed_from_and_reordered(gui, leika_page):
    """Each edit reports the whole list in its new order."""
    page = leika_page
    entries = gui.add_list("Tags", ("alpha", "beta", "gamma"))
    boxes = page.locator("[data-leika-list-entry]")
    rows = page.locator("[data-leika-list-item]")
    expect(boxes).to_have_count(3)

    # The controls come out inside the box, which keeps its width.
    idle = box(boxes.first)
    rows.first.hover()
    assert box(boxes.first)["width"] == idle["width"]
    for control in ("[data-leika-list-grip]", "[data-leika-list-remove]"):
        bounds = box(page.locator(control).first)
        assert idle["x"] <= bounds["x"], (control, bounds, idle)
        assert bounds["x"] + bounds["width"] <= idle["x"] + idle["width"] + 0.5
        assert idle["y"] <= bounds["y"] + 0.5
        assert bounds["y"] + bounds["height"] <= idle["y"] + idle["height"] + 0.5

    boxes.nth(0).fill("ALPHA")
    wait_until(lambda: entries.value == ("ALPHA", "beta", "gamma"))
    page.locator("[data-leika-list-add]").click()
    wait_until(lambda: entries.value == ("ALPHA", "beta", "gamma", ""))
    # The new entry takes the keys, ready to be written.
    expect(boxes.nth(3)).to_be_focused()
    rows.nth(1).hover()
    page.get_by_label("Remove entry 2").click()
    wait_until(lambda: entries.value == ("ALPHA", "gamma", ""))

    # The carried entry's surface is read every frame: it once faded in again
    # at each row it crossed, see-through for most of a drag.
    record_frames(
        page,
        """() => {
          const box = document.querySelector("[data-leika-list-carried] [data-leika-list-entry]");
          return box && getComputedStyle(box).backgroundColor;
        }""",
    )
    rows.first.hover()
    grip_x, grip_y = center(page.get_by_label("Reorder entry 1"))
    second_y = center(rows.nth(1))[1]
    last = box(rows.nth(2))
    page.mouse.move(grip_x, grip_y)
    page.mouse.down()
    # One row down means one row: an entry belongs to the row whose middle is
    # nearest, where it once changed rows half a row early.
    page.mouse.move(grip_x, second_y, steps=6)
    page.wait_for_timeout(250)
    # Nothing is reported until the entry lands.
    assert entries.value == ("ALPHA", "gamma", ""), entries.value
    # A second press, as from another finger, takes no second entry.
    page.get_by_label("Reorder entry 2").dispatch_event("pointerdown", {"pointerId": 2})
    carried = page.locator("[data-leika-list-carried]")
    expect(carried).to_have_count(1)
    expect(carried.locator("[data-leika-list-entry]")).to_have_value("ALPHA")
    assert carried.evaluate("row => getComputedStyle(row).transform") != "none"
    assert carried.evaluate("row => Number(getComputedStyle(row).zIndex)") > 0
    # The row it would land in has stepped aside.
    assert rows.nth(1).evaluate("row => getComputedStyle(row).transform") != "none"
    # Only the entry in hand shows its controls, not each row the cursor passes.
    assert showing_controls(page) == ["ALPHA"]

    page.mouse.move(grip_x, last["y"] + last["height"] / 2, steps=6)
    # Dragged past the end, it stops at the last row.
    page.mouse.move(grip_x, last["y"] + 400, steps=4)
    assert abs(box(carried)["y"] - last["y"]) < 1.5
    page.mouse.up()
    wait_until(lambda: entries.value == ("gamma", "", "ALPHA"))
    paints = [paint for paint in recorded_frames(page) if paint is not None]
    assert paints, "the carried row was never sampled"
    see_through = [paint for paint in paints if "/" in paint or paint == "rgba(0, 0, 0, 0)"]
    assert see_through == [], f"{len(see_through)} frames of a see-through carried row"
    expect(carried).to_have_count(0)
    assert rows_at_rest(page)

    # The keyboard moves an entry too, and its keys follow it to its new row.
    rows.nth(2).hover()
    page.get_by_label("Reorder entry 3").click()
    page.keyboard.press("ArrowUp")
    page.mouse.move(0, 0)
    wait_until(lambda: entries.value == ("gamma", "ALPHA", ""))
    expect(page.get_by_label("Reorder entry 2")).to_be_focused()
    assert rows_at_rest(page)


def test_a_list_shows_its_controls_to_the_row_being_worked_on(gui, leika_page):
    """An entry's controls show on the row the pointer or the keys are working,
    on no other, and on none once both have gone elsewhere."""
    page = leika_page
    entries = gui.add_list("Items", ("alpha", "beta", "gamma"))
    rows = page.locator("[data-leika-list-item]")
    expect(rows).to_have_count(3)

    def look_away() -> None:
        page.mouse.move(2.0, 2.0)
        page.wait_for_timeout(150)

    rows.nth(1).hover()
    assert showing_controls(page) == ["beta"]
    look_away()
    assert showing_controls(page) == []

    # A drag leaves focus on the moved entry's grip, but the controls go with the cursor.
    rows.first.hover()
    grip = center(page.get_by_label("Reorder entry 1"))
    drag(page, grip, (grip[0], center(rows.nth(1))[1]))
    wait_until(lambda: entries.value == ("beta", "alpha", "gamma"))
    look_away()
    expect(page.get_by_label("Reorder entry 2")).to_be_focused()
    assert showing_controls(page) == []
    # An arrow key works the row, so it shows its controls without the cursor.
    page.keyboard.press("ArrowUp")
    look_away()
    wait_until(lambda: entries.value == ("alpha", "beta", "gamma"))
    assert showing_controls(page) == ["alpha"]

    # Tab out of a box lands on that row's grip, which shows itself.
    page.get_by_label("Items entry 3").click()
    look_away()
    assert showing_controls(page) == []
    page.keyboard.press("Tab")
    expect(page.get_by_label("Reorder entry 3")).to_be_focused()
    assert showing_controls(page) == ["gamma"]
    page.locator("[data-leika-list-add]").click()
    wait_until(lambda: entries.value == ("alpha", "beta", "gamma", ""))
    look_away()
    assert showing_controls(page) == []

    # A focused box lifts itself over its neighbors, and once covered its own
    # controls, swallowing their clicks.
    page.get_by_label("Items entry 2").click()
    page.keyboard.type("!")
    wait_until(lambda: entries.value == ("alpha", "beta!", "gamma", ""))
    rows.nth(1).hover()
    page.get_by_label("Remove entry 2").click()
    wait_until(lambda: entries.value == ("alpha", "gamma", ""))


def test_a_carried_entry_keeps_up_with_the_pointer_and_keys_move_entries_at_once(gui, leika_page):
    page = leika_page
    page.emulate_media(reduced_motion="no-preference")
    entries = gui.add_list("Order", ("a", "b", "c", "d"))
    rows = page.locator("[data-leika-list-item]")
    expect(rows).to_have_count(4)
    rows.first.hover()
    x, y = center(page.get_by_label("Reorder entry 1"))
    page.evaluate(
        "() => addEventListener('pointermove', (e) => (window.__pointerY = e.clientY), true)"
    )
    page.mouse.move(x, y)
    page.mouse.down()
    record_frames(
        page,
        """() => {
          const row = document.querySelector("[data-leika-list-carried]");
          return row && window.__pointerY !== undefined
            ? Math.round(row.getBoundingClientRect().top - window.__pointerY)
            : null;
        }""",
    )
    for step in range(1, 9):
        page.mouse.move(x, y + 7 * step)
        page.evaluate("() => new Promise(requestAnimationFrame)")
    page.evaluate("() => new Promise(requestAnimationFrame)")
    offsets = [offset for offset in recorded_frames(page) if offset is not None]
    # In the same frame as the pointer, the row keeps its grab offset; a frame
    # behind, the offset alternates as frames with and without a move do.
    assert len(offsets) > 4 and max(offsets) - min(offsets) <= 1, offsets
    # Rows step aside on the shared curve.
    curve = "cubic-bezier(0.23, 1, 0.32, 1)"
    assert rows.nth(1).evaluate("row => row.style.transition").endswith("var(--ease-out)")
    assert rows.nth(1).evaluate("row => getComputedStyle(row).transitionTimingFunction") == curve
    page.mouse.up()
    wait_until(lambda: entries.value[0] != "a")
    landing = page.evaluate(
        """() => document.getAnimations()
          .filter((a) => a.effect?.target?.matches?.("[data-leika-list-item]"))
          .map((a) => a.effect.getTiming().easing)"""
    )
    # The entry lands, and the row it passed steps back, on the same curve.
    assert landing and set(landing) == {curve}, landing

    # A key moves an entry at once, without a slide to watch.
    wait_until(lambda: rows_at_rest(page))
    before = entries.value
    page.keyboard.press("ArrowUp")
    wait_until(lambda: entries.value != before)
    sliding = page.evaluate(
        """() => document.getAnimations()
          .filter((a) => a.effect?.target?.matches?.("[data-leika-list-item]")).length"""
    )
    assert sliding == 0


def test_a_rows_icon_buttons_say_what_they_do_in_the_shared_tooltip(gui, leika_page):
    """A list entry's grip and remove, a color row's reset and picker, and a
    mini form's send show what they do in the tooltip the header's buttons
    use, not a native title; a checklist entry's words carry no title either."""
    page = leika_page
    gui.add_list("Items", ("alpha", "beta"))
    gui.add_list("To do", (("Sweep gain", True),), mark="check")
    tint = gui.add_color("Tint", (40, 120, 200))
    tint.value = (0, 0, 0)
    with gui.add_form(mini=True):
        gui.add_text("Search", "")
    tooltip = page.locator('[data-slot="tooltip-content"][data-open]')

    page.locator("[data-leika-list-item]").first.hover()
    for control, hint in (("grip", "Drag to reorder"), ("remove", "Remove")):
        page.locator(f"[data-leika-list-{control}]").first.hover()
        expect(tooltip).to_have_text(hint)
    for control, hint in (
        ("[data-leika-color-reset]", "Reset Tint"),
        ("[data-leika-form-send]", "Send Search"),
    ):
        page.locator(control).hover()
        expect(tooltip).to_have_text(hint)
    expect(page.get_by_test_id("control-panel").locator("[title]")).to_have_count(0)

    find_gui_row(page, "Tint").locator("[data-leika-color-trigger]").click()
    popover = page.locator("[data-leika-color-popover]:visible")
    # The eyedropper, or the system picker laid over it where there is none.
    popover.locator('[data-leika-color-eyedropper], input[type="color"]').last.hover()
    expect(tooltip).to_have_text(re.compile(r"^Pick a color (from the screen|with the system)"))
    expect(popover.locator("[title]")).to_have_count(0)


def test_a_labeled_rows_hint_opens_at_its_label(gui, leika_page):
    """A labeled row's hint is its label's: hovering the control opens none,
    while hovering the label, or keyboard focus on the control, opens it above
    the label with its arrow on the label's words. A click into a text field
    opens none, and a control in the row with a tooltip of its own, as a
    color's reset, shows only that one."""
    page = leika_page
    gui.add_checkbox("Animate", True, hint="Animate the scene")
    gui.add_text("Title", "Untitled", hint="Shown above the plot")
    tint = gui.add_color("Tint", (40, 120, 200), hint="Overlay color")
    tint.value = (0, 0, 0)
    tooltip = page.locator('[data-slot="tooltip-content"][data-open]')
    checkbox = page.get_by_role("checkbox", name="Animate")

    def at_label(row: str, hint: str) -> None:
        expect(tooltip).to_have_text(hint)
        arrow = tooltip.locator(":scope > [data-side]")
        expect(tooltip).to_have_attribute("data-side", "top")
        expect(arrow).to_have_attribute("data-side", "top")
        label = find_gui_row(page, row).locator("label")
        words = box(label.locator("[data-leika-hover-scroll-content] > span"))
        tip, point = box(tooltip), box(arrow)
        assert tip["y"] + tip["height"] <= box(label)["y"], (tip, box(label))
        tip_x = point["x"] + point["width"] / 2
        assert words["x"] <= tip_x <= words["x"] + words["width"], (point, words)
        assert 0 <= words["y"] - (point["y"] + point["height"]) <= 10, (point, words)

    checkbox.hover()
    page.wait_for_timeout(900)
    expect(tooltip).to_have_count(0)
    find_gui_row(page, "Animate").locator("label").hover()
    at_label("Animate", "Animate the scene")

    # Keyboard focus shows the same tooltip; focus placed without a key
    # shows none.
    page.mouse.move(800, 650)
    expect(tooltip).to_have_count(0)
    checkbox.focus()
    page.wait_for_timeout(300)
    expect(tooltip).to_have_count(0)
    page.keyboard.press("Tab")
    expect(find_gui_input(page, "Title")).to_be_focused()
    at_label("Title", "Shown above the plot")
    page.keyboard.press("Shift+Tab")
    at_label("Animate", "Animate the scene")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    at_label("Tint", "Overlay color")
    page.keyboard.press("Tab")
    expect(page.locator("[data-leika-color-reset]")).to_be_focused()
    expect(tooltip).to_have_text(["Reset Tint"])
    page.keyboard.press("Escape")
    expect(tooltip).to_have_count(0)

    find_gui_input(page, "Title").click()
    page.wait_for_timeout(900)
    expect(tooltip).to_have_count(0)


def test_a_right_to_left_value_lays_out_from_its_start(gui, leika_page):
    """Text fields, the textarea and list entries take their direction from
    their value, so Hebrew or Arabic starts at the right and is cut short at
    the left, while Latin text stays left to right."""
    page = leika_page
    gui.add_text("Name", "שלום עולם")
    gui.add_text("Notes", "مرحبا بالعالم", multiline=True)
    gui.add_list("Tags", ("עברית", "latin"))
    gui.add_text("Plain", "hello")
    for field in (
        find_gui_input(page, "Name"),
        page.get_by_label("Notes", exact=True),
        page.get_by_label("Tags entry 1"),
    ):
        expect(field).to_have_css("direction", "rtl")
    for field in (find_gui_input(page, "Plain"), page.get_by_label("Tags entry 2")):
        expect(field).to_have_css("direction", "ltr")


def test_text_fields_set_16px_text_on_a_touch_screen(leika_server, page):
    """Below 16px a phone zooms in on the field it focuses."""
    gui = leika_server.gui
    gui.add_text("Name", "Ada")
    gui.add_text("Notes", "", multiline=True)
    gui.add_number("Rate", 0.5)
    gui.add_list("Tags", ("alpha",))
    fields = ("Name", "Notes", "Rate", "Tags entry 1")
    desktop = open_leika(page, leika_server.url)
    for name in fields:
        expect(desktop.get_by_label(name, exact=True)).not_to_have_css("font-size", "16px")
    context = page.context.browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        for name in fields:
            expect(phone.get_by_label(name, exact=True)).to_have_css("font-size", "16px")
    finally:
        context.close()


def test_touch_drags_a_list_entry_beside_a_parted_remove(leika_server, page):
    """On a touch screen the grip keeps the gesture from the browser's scroll,
    and stands 4px from Remove, the room its entry leaves growing to match."""
    entries = leika_server.gui.add_list("Tags", ("alpha", "beta"))
    context = page.context.browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        grip = phone.get_by_role("button", name="Reorder entry 1", exact=True)
        remove = phone.get_by_role("button", name="Remove entry 1", exact=True)
        expect(grip).to_be_visible()
        assert box(remove)["x"] - (box(grip)["x"] + box(grip)["width"]) >= 3.5
        expect(phone.locator("[data-leika-list-entry]").first).to_have_css("padding-right", "44px")
        start = center(grip)
        touch_drag(phone, start, (start[0], start[1] + 30))
        wait_until(lambda: entries.value == ("beta", "alpha"))
    finally:
        context.close()


def test_a_frozen_list_keeps_its_length_and_order(gui, leika_page):
    """Nothing can be added, removed or moved, but the text stays editable."""
    entries = gui.add_list("Fixed", ("read", "only"), frozen=True)
    boxes = leika_page.locator("[data-leika-list-entry]")
    expect(boxes).to_have_count(2)
    for control in ("grip", "remove", "add"):
        expect(leika_page.locator(f"[data-leika-list-{control}]")).to_have_count(0)
    boxes.nth(1).fill("edited")
    wait_until(lambda: entries.value == ("read", "edited"))

    entries.frozen = False
    expect(leika_page.locator("[data-leika-list-add]")).to_have_count(1)
    expect(leika_page.locator("[data-leika-list-grip]")).to_have_count(2)


@pytest.mark.parametrize("change", ["value", "disabled", "frozen"])
def test_a_change_from_python_ends_a_list_drag_without_a_drop(gui, leika_page, change):
    """A drag holds entries by place, so a list replaced, disabled or frozen
    under it drops nothing; only a list still editable takes the next drag."""
    page = leika_page
    entries = gui.add_list("Order", ("a", "b", "c"))
    rows = page.locator("[data-leika-list-item]")
    carried = page.locator("[data-leika-list-carried]")
    expect(rows).to_have_count(3)
    rows.first.hover()
    grip = center(page.get_by_label("Reorder entry 1"))
    last = (grip[0], center(rows.nth(2))[1])
    page.mouse.move(*grip)
    page.mouse.down()
    page.mouse.move(*last, steps=4)
    expect(carried).to_have_count(1)
    if change == "value":
        entries.value = ("x", "y", "z")
    else:
        setattr(entries, change, True)
    expect(carried).to_have_count(0)
    page.mouse.up()

    drag(page, grip, last)
    if change == "value":
        wait_until(lambda: entries.value == ("y", "z", "x"))
    else:
        page.wait_for_timeout(250)
        assert entries.value == ("a", "b", "c")


def test_long_and_blank_text_fits_its_row(gui, leika_page):
    """A narrow stack of rows gives their labels at most 35% of its width, which
    these full-width rows share; a long hint wraps
    inside its tooltip; a blank folder label is no folder; labels carry no
    native tooltip repeating their own text; color codes are not
    spellchecked or autofilled."""
    path = "/mnt/datasets/allegro/episodes/2025-09-14/IMG_20250914_183022_HDR_portrait_edited.npz"
    gui.add_checkbox("Top level", True, hint=f"Reads {path}")
    with gui.add_folder("   "):
        gui.add_checkbox("Ungrouped", True)
    with gui.add_folder("Outer"):
        gui.add_checkbox("One deep", True)
    gui.add_color("Tint", (40, 120, 200))

    def label_and_row(label: str) -> tuple[float, float]:
        row = find_gui_row(leika_page, label)
        return box(row.locator("label").first)["width"], box(row)["width"]

    expect(leika_page.get_by_role("checkbox", name="Ungrouped")).to_be_visible()
    expect(leika_page.locator("[data-leika-section-trigger]")).to_have_text(["Outer"])
    assert label_and_row("Top level")[0] == pytest.approx(96, abs=0.5)
    leika_page.get_by_test_id("control-panel").evaluate("el => (el.style.width = '220px')")
    for label in ("Top level", "One deep"):
        wait_until(lambda label=label: label_and_row(label)[0] < 90)
        width, row = label_and_row(label)
        assert width == pytest.approx(0.35 * row, abs=0.5)

    expect(find_gui_row(leika_page, "Top level").locator("label[title]")).to_have_count(0)

    find_gui_row(leika_page, "Top level").locator("label").hover()
    tooltip = leika_page.locator('[data-slot="tooltip-content"]', has_text=path)
    expect(tooltip).to_be_visible()
    assert tooltip.evaluate("element => element.scrollWidth <= element.clientWidth")
    leika_page.mouse.move(800, 650)

    find_gui_row(leika_page, "Tint").locator("[data-leika-color-trigger]").click()
    fields = leika_page.locator("[data-leika-color-popover]:visible [data-leika-color-output]")
    expect(fields.first).to_be_visible()
    for field in fields.all():
        expect(field).to_have_attribute("spellcheck", "false")
        expect(field).to_have_attribute("autocomplete", "off")


def test_an_animated_progress_bar_pulses_only_when_motion_is_welcome(gui, leika_page):
    gui.add_progress_bar(40, animated=True)
    progress = leika_page.locator('[data-slot="progress"]')
    expect(progress).to_have_css("animation-name", "none")
    leika_page.emulate_media(reduced_motion="no-preference")
    expect(progress).to_have_css("animation-name", "pulse")


def test_html_keeps_to_the_panel_width(gui, leika_page):
    """A long word wraps, and a wide table scrolls sideways inside the HTML
    rather than widening the panel."""
    gui.add_html(
        f"<p data-word>{'x' * 300}</p>"
        '<table data-wide style="width: 600px"><tr><td>wide</td></tr></table>'
    )
    word = leika_page.locator("[data-word]")
    html = word.locator("xpath=..")
    expect(word).to_be_visible()
    assert word.evaluate("element => element.scrollWidth <= element.clientWidth")
    assert html.evaluate("element => element.scrollWidth > element.clientWidth")
    stack = html.locator("xpath=ancestor::*[@data-leika-gui-container][1]")
    assert box(html)["width"] <= box(stack)["width"] + 0.5
    panel = box(leika_page.get_by_test_id("control-panel"))
    assert box(html)["x"] + box(html)["width"] <= panel["x"] + panel["width"]


def test_each_markdown_block_runs_from_its_own_start(gui, leika_page):
    """A paragraph, heading or list in Hebrew or Arabic takes its direction
    from its own text, beside English blocks that keep theirs."""
    gui.add_text(
        None,
        "## כותרת\n\nمرحبا بالعالم\n\nAn English paragraph.\n\n- פריט ראשון\n- פריט שני",
        editable=False,
        markdown=True,
        multiline=True,
    )
    blocks = leika_page.locator(".typeset > *")
    expect(blocks).to_have_count(4)
    directions = blocks.evaluate_all("els => els.map((el) => getComputedStyle(el).direction)")
    assert directions == ["rtl", "rtl", "ltr", "rtl"]
