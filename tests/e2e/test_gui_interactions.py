from __future__ import annotations

import re
import threading
import time

import numpy as np
import pytest
from playwright.sync_api import Locator, Page, expect

from .utils import (
    assert_dialog_on_top,
    box,
    center,
    drag,
    find_gui_input,
    find_gui_row,
    wait_until,
)


def test_core_controls_render_and_update(leika_server, leika_page):
    leika_server.gui.add_text(None, "## Controls", editable=False, markdown=True, multiline=True)
    checkbox = leika_server.gui.add_checkbox("Enabled", initial_value=True)
    text = leika_server.gui.add_text("Name", initial_value="Leika")
    dropdown = leika_server.gui.add_dropdown("Mode", options=("Fast", "Accurate"), searchable=True)
    leika_server.gui.add_button("Run")

    enabled = find_gui_row(leika_page, "Enabled").get_by_role("checkbox")
    expect(enabled).to_be_checked()
    enabled.click()
    wait_until(lambda: checkbox.value is False)

    name = find_gui_input(leika_page, "Name")
    expect(name).to_have_value("Leika")
    text.value = "Updated"
    expect(name).to_have_value("Updated")
    expect(name.locator("xpath=parent::*")).to_have_attribute("data-slot", "field-content")

    mode_row = find_gui_row(leika_page, "Mode")
    mode = mode_row.locator('[data-slot="combobox-trigger"]')
    expect(mode).to_be_visible()
    expect(mode_row.locator('[data-slot="select-trigger"]')).to_have_count(0)
    mode.click()
    leika_page.get_by_role("combobox", name="Search options").fill("accu")
    expect(leika_page.get_by_role("option", name="Fast", exact=True)).to_have_count(0)
    leika_page.get_by_role("option", name="Accurate", exact=True).click()
    wait_until(lambda: dropdown.value == "Accurate")
    expect(mode).to_contain_text("Accurate")

    run_button = leika_page.get_by_role("button", name="Run")
    expect(run_button.locator("xpath=ancestor::*[@data-leika-gui-container][1]")).to_be_visible()


def test_button_and_upload_hints_and_visibility(leika_server, leika_page):
    leika_server.gui.add_button("Hinted action", hint="Runs the action once.", color="inverse")
    leika_server.gui.add_button("Hidden action", visible=False)
    leika_server.gui.add_upload_button(
        "Import image", hint="Choose a PNG image.", mime_type="image/png"
    )
    leika_server.gui.add_upload_button("Hidden import", visible=False)

    for name, hint in (
        ("Hinted action", "Runs the action once."),
        ("Import image", "Choose a PNG image."),
    ):
        button = leika_page.get_by_role("button", name=name, exact=True)
        expect(button).to_have_attribute("data-slot", "button")
        expect(button.locator('xpath=ancestor::*[@data-slot="tooltip-trigger"][1]')).to_have_count(
            1
        )
        button.hover()
        expect(leika_page.locator('[data-slot="tooltip-content"]', has_text=hint)).to_be_visible()
    expect(leika_page.get_by_role("button", name="Hidden action")).to_have_count(0)
    expect(leika_page.get_by_role("button", name="Hidden import")).to_have_count(0)
    file_input = leika_page.locator('input[type="file"][accept="image/png"]')
    expect(file_input).to_have_count(1)
    expect(file_input).to_be_hidden()


def test_a_multi_part_upload_completes_through_the_acknowledged_wire_path(leika_server, leika_page):
    upload = leika_server.gui.add_upload_button(
        "Import recording", mime_type="application/octet-stream"
    )
    # One byte into a second chunk exercises the first ACK, a cumulative ACK and the final ACK.
    contents = bytes(range(256)) * 2048 + b"!"
    file_input = leika_page.locator('input[type="file"][accept="application/octet-stream"]')
    file_input.set_input_files(
        {"name": "recording.bin", "mimeType": "application/octet-stream", "buffer": contents}
    )

    wait_until(lambda: upload.value.name == "recording.bin" and upload.value.content == contents)
    expect(leika_page.get_by_role("button", name="Import recording")).to_be_enabled()
    expect(leika_page.locator("[data-leika-upload-error]")).to_have_count(0)
    expect(leika_page.locator('[data-slot="progress"]')).to_have_count(0)


def open_form(page: Page) -> Locator:
    popover = page.locator("[data-leika-form-popover]")
    if popover.count() == 0:
        page.locator("[data-leika-form-trigger]").click()
        expect(popover).to_be_visible()
    return popover


def test_a_form_opens_from_one_row_into_a_popout(leika_server, leika_page):
    """The fields are in the popout; Submit, Enter and a Python submit all
    reach Python and close it, and Reset restores the declared values."""
    submits: list[int] = []
    with leika_server.gui.add_form(label="Profile") as form:
        name = leika_server.gui.add_text("Name", initial_value="Ada")
    form.on_submit(lambda _: submits.append(len(submits) + 1))

    trigger = find_gui_row(leika_page, "Profile").locator("[data-leika-form-trigger]")
    expect(trigger).to_have_text("Open form")
    expect(trigger).to_have_attribute("data-leika-button-color", "default")
    expect(leika_page.get_by_label("Name")).to_have_count(0)

    popout = open_form(leika_page)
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
    expect(popout).to_have_count(0)

    # Not waiting on the edit lets the submit share its throttle window, which
    # once replaced the edit; WebsocketUtils.test.ts pins that case.
    field = open_form(leika_page).get_by_label("Name")
    field.fill("Grace")
    field.press("Enter")
    wait_until(lambda: submits == [1, 2])
    assert name.value == "Grace"
    expect(popout).to_have_count(0)

    open_form(leika_page)
    form.submit_form()
    wait_until(lambda: submits == [1, 2, 3])
    expect(popout).to_have_count(0)

    # Without a label, the trigger takes the whole row.
    with leika_server.gui.add_form():
        leika_server.gui.add_text("Comment", initial_value="")
    triggers = leika_page.locator("[data-leika-form-trigger]")
    expect(triggers).to_have_count(2)
    assert box(triggers.nth(1))["width"] > box(trigger)["width"]
    assert triggers.nth(1).locator("xpath=ancestor::*[@data-leika-gui-row]").count() == 0


def test_a_forms_action_buttons_render_below_its_fields(leika_server, leika_page):
    """For a client that watched the form being built, one that arrives to
    find it finished, and a field added afterwards."""
    with leika_server.gui.add_form(label="Profile") as form:
        leika_server.gui.add_text("Name", initial_value="Ada")
        leika_server.gui.add_checkbox("Subscribe", initial_value=False)

    def assert_submit_is_last() -> None:
        open_form(leika_page)
        save = leika_page.get_by_role("button", name="Submit", exact=True)
        button = box(save)
        rows = leika_page.locator("form", has=save).locator("[data-leika-gui-row]")
        for index in range(rows.count()):
            row = rows.nth(index)
            if row.get_by_role("button", name="Submit", exact=True).count():
                continue
            bounds = box(row)
            assert bounds["y"] + bounds["height"] <= button["y"] + 0.5, (index, bounds, button)

    assert_submit_is_last()
    leika_page.reload()
    assert_submit_is_last()
    with form:
        leika_server.gui.add_text("Nickname", initial_value="")
    expect(find_gui_row(leika_page, "Nickname")).to_be_visible()
    assert_submit_is_last()


def test_a_mini_form_sends_from_the_end_of_its_field_row(leika_server, leika_page):
    submits: list[str] = []
    with leika_server.gui.add_form(mini=True) as mini:
        query = leika_server.gui.add_text("Search", initial_value="")
    mini.on_submit(lambda _: submits.append(query.value))

    field = find_gui_input(leika_page, "Search")
    send = leika_page.locator("[data-leika-form-send]")
    expect(field).to_be_visible()
    expect(leika_page.locator("[data-leika-form-trigger]")).to_have_count(0)
    bounds = box(send)
    assert bounds["width"] == bounds["height"], bounds

    field.fill("comets")
    wait_until(lambda: query.value == "comets")
    send.click()
    wait_until(lambda: submits == ["comets"])
    field.fill("again")
    wait_until(lambda: query.value == "again")
    field.press("Enter")
    wait_until(lambda: submits == ["comets", "again"])


def test_a_popup_opens_folder_like_contents_from_a_labelled_row(leika_server, leika_page):
    with leika_server.gui.add_folder("Render options", popup=True) as popup:
        axes = leika_server.gui.add_checkbox("Show axes", initial_value=True)
        with leika_server.gui.add_folder("Advanced"):
            leika_server.gui.add_number("Line width", initial_value=2.0)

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
    expect(popout).to_have_count(0)

    # An empty popup is disabled until it has contents.
    empty = leika_server.gui.add_folder("Empty popup", popup=True)
    empty_trigger = find_gui_row(leika_page, "Empty popup").locator("[data-leika-popup-trigger]")
    expect(empty_trigger).to_be_disabled()
    with empty:
        late = leika_server.gui.add_text("Late field", initial_value="")
    expect(empty_trigger).to_be_enabled()
    empty_trigger.click()
    late_field = leika_page.get_by_role("textbox", name="Late field")
    expect(late_field).to_be_visible()
    late.remove()
    expect(late_field).to_have_count(0)
    expect(empty_trigger).to_have_attribute("aria-expanded", "false")

    popup.visible = False
    expect(leika_page.locator("[data-leika-popup-popover]")).to_have_count(0)
    expect(leika_page.get_by_role("button", name="Open popup")).to_have_count(1)


def test_a_button_group_reports_every_press_and_marks_none_of_them(leika_server, leika_page):
    handle = leika_server.gui.add_button(("One", "Two", "Three"), label="Render mode")
    clicks: list[str] = []
    handle.on_click(lambda event: clicks.append(event.target.value))

    row = find_gui_row(leika_page, "Render mode")
    one = row.get_by_role("button", name="One", exact=True)
    two = row.get_by_role("button", name="Two", exact=True)
    two.click()
    wait_until(lambda: handle.value == "Two" and clicks == ["Two"])
    # A repeat press is reported, not swallowed as a selection no-op.
    two.click()
    wait_until(lambda: len(clicks) >= 2)
    assert clicks == ["Two", "Two"]
    for option in (one, two):
        assert option.get_attribute("aria-pressed") is None
        assert option.get_attribute("data-state") is None


def test_marked_slider_drag_survives_unrelated_streaming_rerenders(leika_server, leika_page):
    slider = leika_server.gui.add_slider(
        "Streaming slider",
        min=0.0,
        max=10.0,
        step=0.1,
        initial_value=1.0,
        marks=((0.0, "low"), (5.0, "mid"), (10.0, "high")),
        hint="Tooltip stays structurally stable while dragging.",
    )
    stream = leika_server.gui.add_number("Streaming counter", initial_value=0, disabled=True)

    row = find_gui_row(leika_page, "Streaming slider")
    thumb = row.locator('[data-slot="slider-thumb"]')
    slider_role = row.get_by_role("slider")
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

    stop_stream = threading.Event()
    stream_started = threading.Event()

    def update_unrelated_handle() -> None:
        counter = 0
        while not stop_stream.wait(0.005):
            counter += 1
            stream.value = counter
            stream_started.set()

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

        def value() -> float:
            return float(slider_role.get_attribute("aria-valuenow") or "0")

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


def test_multislider_stops_if_disabled_mid_drag(leika_server, leika_page):
    handle = leika_server.gui.add_multi_slider(
        "Range", min=0, max=10, step=1, initial_value=(0, 3, 10)
    )
    thumb = find_gui_row(leika_page, "Range").locator('[data-slot="slider-thumb"]').nth(1)
    expect(thumb).to_be_visible()
    start_x, y = center(thumb)
    leika_page.mouse.move(start_x, y)
    leika_page.mouse.down()
    leika_page.mouse.move(start_x + 20, y)
    leika_page.wait_for_timeout(150)
    assert handle.value[1] != 3

    handle.disabled = True
    leika_page.wait_for_timeout(150)
    value_when_disabled = handle.value
    leika_page.mouse.move(start_x + 90, y)
    leika_page.wait_for_timeout(150)
    leika_page.mouse.up()
    assert handle.value == value_when_disabled


def test_multislider_track_click_and_keyboard_are_accessible(leika_server, leika_page):
    handle = leika_server.gui.add_multi_slider(
        "Accessible range", min=0.1, max=1.1, step=0.2, initial_value=(0.1, 0.5, 1.1)
    )
    slider = find_gui_row(leika_page, "Accessible range").locator('[data-leika-slider="multi"]')
    roles = slider.get_by_role("slider")
    expect(slider.locator('[data-slot="slider-thumb"]')).to_have_count(3)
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


def test_a_slider_laid_out_while_hidden_places_its_thumb_when_shown(leika_server, leika_page):
    tabs = leika_server.gui.add_tab_group()
    with tabs.add_tab("Alpha"):
        leika_server.gui.add_text(None, "Alpha body", editable=False, markdown=True)
    with tabs.add_tab("Beta"):
        leika_server.gui.add_slider(
            "Hidden slider", min=0.0, max=1.0, step=0.01, initial_value=0.75
        )
    expect(leika_page.get_by_text("Alpha body", exact=True)).to_be_visible()

    leika_page.get_by_role("tab", name="Beta", exact=True).click()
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


def test_the_slider_number_box_is_opt_in(leika_server, leika_page):
    plain = leika_server.gui.add_slider("Trail", min=0.0, max=1.0, step=0.01, initial_value=0.5)
    leika_server.gui.add_slider(
        "Speed", min=0.0, max=1.0, step=0.01, initial_value=0.5, show_value=True
    )

    plain_row = find_gui_row(leika_page, "Trail")
    shown_row = find_gui_row(leika_page, "Speed")
    expect(plain_row.locator("[data-leika-slider]")).to_be_visible()
    expect(plain_row.get_by_label("Trail value")).to_have_count(0)
    expect(shown_row.get_by_label("Speed value")).to_have_value("0.5")
    # The box costs the track its width.
    plain_track = box(plain_row.locator("[data-leika-slider]"))
    shown_track = box(shown_row.locator("[data-leika-slider]"))
    assert plain_track["width"] > shown_track["width"] + 40

    plain.show_value = True
    expect(plain_row.get_by_label("Trail value")).to_have_value("0.5")


def test_command_palette_opens_from_the_header_and_keyboard(leika_server, leika_page):
    """The header offers the palette once the page has commands, without
    folding the panel; Mod+K opens it with fuzzy search, Enter runs the
    selected command and Escape closes it."""
    trigger = leika_page.get_by_test_id("control-panel").locator(
        "[data-leika-command-palette-trigger]"
    )
    expect(trigger).to_have_count(0)
    triggered: list[str] = []
    leika_server.gui.add_command(
        "Export workspace",
        lambda: triggered.append("export"),
        description="Save all visible panes",
    )
    leika_server.gui.add_command(
        "Reset layout",
        lambda: triggered.append("reset"),
        description="Restore the default pane arrangement",
    )

    expect(trigger).to_have_attribute("aria-label", "Command palette")
    trigger.click()
    palette = leika_page.locator("[data-leika-command-palette]")
    expect(palette).to_contain_text("Reset layout")
    expect(leika_page.locator("[data-leika-collapsed]")).to_have_count(0)
    leika_page.keyboard.press("Escape")
    expect(palette).to_have_count(0)

    leika_page.keyboard.press("Control+K")
    search = palette.get_by_role("combobox", name="Search commands")
    expect(search).to_be_focused()
    search.fill("export workspce")
    actions = palette.locator("[data-leika-command-list] [data-leika-command-action]")
    target = actions.filter(has_text="Export workspace")
    expect(target).to_have_attribute("aria-selected", "true")
    expect(actions.filter(has_text="Reset layout")).to_have_count(0)
    search.press("Enter")
    expect(palette).to_have_count(0)
    wait_until(lambda: triggered == ["export"])

    leika_page.keyboard.press("Control+K")
    expect(palette.get_by_role("combobox", name="Search commands")).to_have_value("")


def test_visibility_toggles_uniformly_across_element_kinds(leika_server, leika_page):
    folder = leika_server.gui.add_folder("Group")
    with folder:
        leika_server.gui.add_text("Nested", initial_value="inside")
    handles = [
        folder,
        leika_server.gui.add_slider("Gain", min=0.0, max=1.0, step=0.1, initial_value=0.5),
        leika_server.gui.add_text(
            None, "## Heading", editable=False, markdown=True, multiline=True
        ),
        leika_server.gui.add_image(np.zeros((8, 12, 3), dtype=np.uint8), label="Preview"),
    ]
    shown = (
        find_gui_row(leika_page, "Nested"),
        find_gui_row(leika_page, "Gain"),
        leika_page.get_by_role("heading", name="Heading"),
        leika_page.locator('[data-slot="field-label"]', has_text="Preview"),
    )
    for visible in (True, False, True):
        for handle in handles:
            handle.visible = visible
        for locator in shown:
            if visible:
                expect(locator).to_be_visible(timeout=15_000)
            else:
                expect(locator).to_have_count(0)


# Counts, per copy of a labelled image, the samples where it was not the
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


def test_live_image_keeps_last_frame_mounted_during_replacements(leika_server, leika_page):
    image = leika_server.gui.add_image(
        np.zeros((18, 24, 3), dtype=np.uint8), label="Live preview", format="png"
    )
    inline_image = leika_page.locator('[data-leika-gui-container] img[alt="Live preview"]')
    expect(inline_image).to_be_visible(timeout=15_000)
    leika_page.get_by_role("button", name="Expand image").click()
    viewer = leika_page.get_by_role("dialog", name="Live preview", exact=True)
    expect(viewer.get_by_role("img", name="Live preview", exact=True)).to_be_visible()

    def publish_frames() -> None:
        time.sleep(0.15)
        for index in range(24):
            image.image = np.full((18, 24, 3), (index * 11) % 256, dtype=np.uint8)
            time.sleep(0.025)

    producer = threading.Thread(target=publish_frames, daemon=True)
    producer.start()
    continuity = leika_page.evaluate(WATCH_IMAGE_CONTINUITY, "Live preview")
    producer.join(timeout=2.0)
    assert not producer.is_alive()
    for kind in ("inline", "expanded"):
        assert continuity[kind]["replacements"] > 0, continuity
        assert continuity[kind]["missing"] == 0, continuity


@pytest.mark.plotly
def test_images_and_plots_share_their_expand_chrome(leika_server, leika_page):
    """Both expand through the same control into a preview titled the same
    way; an image's stacked label is typographically a row label, and a
    chart's `aspect` is width over height."""
    go = pytest.importorskip("plotly.graph_objects")
    leika_server.gui.add_slider("Threshold", min=0.0, max=1.0, step=0.1, initial_value=0.5)
    leika_server.gui.add_image(np.zeros((20, 30, 3), dtype=np.uint8), label="Preview")
    figure = go.Figure(data=[go.Scatter(x=[0, 1, 2], y=[0, 1, 0])])
    figure.update_layout(margin={"l": 0, "r": 0, "t": 0, "b": 0})
    leika_server.gui.add_plotly(figure, aspect=2.0, config={"staticPlot": True})

    plot = leika_page.locator(".js-plotly-plot")
    expect(plot).to_be_visible(timeout=15_000)
    bounds = box(plot)
    assert bounds["width"] / bounds["height"] == pytest.approx(2.0, rel=0.15)

    def style(locator: Locator, *properties: str) -> dict[str, str]:
        return locator.evaluate(
            "(el, properties) => Object.fromEntries("
            "properties.map(p => [p, getComputedStyle(el)[p]]))",
            list(properties),
        )

    image_button = leika_page.get_by_role("button", name="Expand image")
    plot_button = leika_page.get_by_role("button", name="Expand plot")
    for button in (image_button, plot_button):
        expect(button).to_be_attached(timeout=15_000)
    chrome = ("width", "height", "position")
    assert style(image_button, *chrome) == style(plot_button, *chrome)
    assert style(image_button.locator("svg"), "width", "height") == style(
        plot_button.locator("svg"), "width", "height"
    )
    typography = ("fontSize", "fontWeight", "color", "lineHeight")
    row_label = find_gui_row(leika_page, "Threshold").locator('[data-slot="field-label"]')
    image_label = leika_page.locator('[data-slot="field-label"]', has_text="Preview")
    assert style(image_label, *typography) == style(row_label, *typography)

    # Chrome, not content: hidden until the pointer arrives.
    assert image_button.evaluate("el => getComputedStyle(el).opacity") == "0"
    leika_page.get_by_role("img").first.hover()
    expect(image_button).to_be_visible()

    title = leika_page.locator('[data-slot="dialog-title"]')
    viewer = leika_page.locator('[data-slot="dialog-content"][data-dialog-presentation="viewer"]')
    titles = []
    for button, name in ((image_button, "Preview"), (plot_button, "Plot")):
        button.click()
        expect(viewer).to_be_visible()
        assert_dialog_on_top(viewer)
        # Visible, not merely present: `sr-only` would still have the text.
        expect(title).to_be_visible()
        expect(title).to_have_text(name)
        titles.append(style(title, *typography, "position"))
        leika_page.keyboard.press("Escape")
        expect(title).to_have_count(0)
    assert titles[0] == titles[1], titles


@pytest.mark.plotly
def test_plotly_rejection_recovers_and_does_not_outlive_unmount(leika_server, leika_page):
    go = pytest.importorskip("plotly.graph_objects")
    handle = leika_server.gui.add_plotly(
        go.Figure(go.Scatter(y=[1, 2, 1])), config={"staticPlot": True}
    )
    plot = leika_page.locator(".js-plotly-plot")
    expect(plot).to_be_visible(timeout=15_000)

    leika_page.evaluate(
        """() => {
          window.__leikaPlotlyOriginalReact = window.Plotly.react;
          window.Plotly.react = () => Promise.reject(new Error("expected Plotly test rejection"));
        }"""
    )
    handle.figure = go.Figure(go.Bar(y=[2, 3, 1]))
    render_error = leika_page.get_by_role("status").filter(has_text="Plotly failed to render.")
    expect(render_error).to_have_text("Plotly failed to render.")
    expect(render_error).to_be_visible()

    leika_page.evaluate("() => { window.Plotly.react = window.__leikaPlotlyOriginalReact; }")
    handle.figure = go.Figure(go.Scatter(y=[3, 1, 2]))
    expect(render_error).to_have_count(0)
    expect(plot).to_be_visible(timeout=10_000)

    # A superseded render's late rejection cannot cover the newer valid figure.
    leika_page.evaluate(
        """() => {
          window.Plotly.react = () => new Promise((_resolve, reject) => {
            window.__leikaPlotlyStaleReject = reject;
          });
        }"""
    )
    handle.figure = go.Figure(go.Bar(y=[2, 1, 3]))
    leika_page.wait_for_function("() => typeof window.__leikaPlotlyStaleReject === 'function'")
    leika_page.evaluate(
        """() => {
          const original = window.__leikaPlotlyOriginalReact;
          window.__leikaPlotlyNewerCalls = 0;
          window.Plotly.react = (...args) => {
            window.__leikaPlotlyNewerCalls += 1;
            return original.apply(window.Plotly, args);
          };
        }"""
    )
    handle.figure = go.Figure(go.Scatter(y=[1, 3, 2]))
    leika_page.wait_for_function("() => window.__leikaPlotlyNewerCalls > 0")
    leika_page.evaluate(
        "() => window.__leikaPlotlyStaleReject(new Error('superseded Plotly test rejection'))"
    )
    leika_page.wait_for_timeout(50)
    expect(render_error).to_have_count(0)
    expect(plot).to_be_visible()

    # A render still pending at removal is purged by cleanup, and its later
    # rejection is handled without setting state after unmount.
    leika_page.evaluate(
        """() => {
          const plotly = window.Plotly;
          window.__leikaPlotlyOriginalPurge = plotly.purge;
          window.__leikaPlotlyPurgeCount = 0;
          plotly.react = () => new Promise((_resolve, reject) => {
            window.__leikaPlotlyReject = reject;
          });
          plotly.purge = (node) => {
            window.__leikaPlotlyPurgeCount += 1;
            return window.__leikaPlotlyOriginalPurge.call(plotly, node);
          };
        }"""
    )
    handle.figure = go.Figure(go.Bar(y=[1, 3, 2]))
    leika_page.wait_for_function("() => typeof window.__leikaPlotlyReject === 'function'")
    handle.remove()
    expect(leika_page.get_by_role("button", name="Expand plot")).to_have_count(0)
    leika_page.wait_for_function("() => window.__leikaPlotlyPurgeCount > 0")
    leika_page.evaluate(
        """() => {
          window.Plotly.react = window.__leikaPlotlyOriginalReact;
          window.Plotly.purge = window.__leikaPlotlyOriginalPurge;
          window.__leikaPlotlyReject(new Error("late Plotly test rejection"));
        }"""
    )
    leika_page.wait_for_timeout(50)


def test_dropdown_defaults_to_a_plain_select(leika_server, leika_page):
    """A Select, unlike the searchable Combobox, has no filter box and opens
    with the current option over its trigger, so earlier options sit above it."""
    options = tuple(f"Option {index}" for index in range(1, 9))
    dropdown = leika_server.gui.add_dropdown("Many", options=options, initial_value="Option 6")

    row = find_gui_row(leika_page, "Many")
    trigger = row.locator('[data-slot="select-trigger"]')
    expect(trigger).to_contain_text("Option 6")
    expect(row.locator('[data-slot="combobox-trigger"]')).to_have_count(0)
    trigger.click()
    popup = leika_page.locator('[data-slot="select-content"]')
    expect(popup).to_be_visible()
    expect(leika_page.get_by_role("combobox", name="Search options")).to_have_count(0)
    assert popup.evaluate(
        """el => el.dataset.alignTrigger === "true"
            && el.querySelector('[data-slot="select-item"]').getBoundingClientRect().top
            < document.querySelector('[data-slot="select-trigger"]').getBoundingClientRect().top"""
    )

    leika_page.get_by_role("option", name="Option 5", exact=True).click()
    wait_until(lambda: dropdown.value == "Option 5")
    expect(trigger).to_contain_text("Option 5")
    dropdown.value = "Option 2"
    expect(trigger).to_contain_text("Option 2")


@pytest.mark.parametrize("searchable", [False, True])
def test_open_dropdown_widens_to_its_longest_option_up_to_a_cap(
    searchable, leika_server, leika_page
):
    """An open menu is as wide as its trigger rule or its longest option, up
    to 32rem; a longer option keeps its ellipsis. The rule is the trigger's
    width (at least 9rem), plus 1.75rem for a Combobox, which also keeps its
    width while the filter hides the long option."""
    medium = "a_moderately_long_option_name_for_menus"
    long = " ".join(["A deliberately long option name"] * 5)
    leika_server.gui.add_dropdown("Few", options=("Alpha", "Beta"), searchable=searchable)
    leika_server.gui.add_dropdown("Mid", options=("Short", medium), searchable=searchable)
    leika_server.gui.add_dropdown("Wide", options=("Short", long), searchable=searchable)
    # Closed Select menus stay mounted, so the open one is the one measured.
    popup = leika_page.locator(
        f'[data-slot="{"combobox" if searchable else "select"}-content"][data-open]'
    )
    margin = 28 if searchable else 0
    viewport_width = leika_page.viewport_size["width"]

    def menu_box() -> dict[str, float]:
        # The popup zooms in, so read its positioner's rect and its layout width.
        return popup.evaluate(
            """element => {
              const {left, right} = element.parentElement.getBoundingClientRect();
              return {left, right, width: element.offsetWidth};
            }"""
        )

    def open_menu(label: str) -> tuple[float, dict[str, float]]:
        trigger = find_gui_row(leika_page, label).get_by_role("combobox")
        trigger_width = box(trigger)["width"]
        trigger.click()
        expect(popup).to_be_visible()
        bounds = menu_box()
        # Near the right-docked panel's edge, the menu grows leftward instead.
        assert 0 <= bounds["left"] and bounds["right"] <= viewport_width
        return max(trigger_width, 144) + margin, bounds

    def close_menu() -> None:
        leika_page.keyboard.press("Escape")
        expect(popup).to_be_hidden()

    def overflows(option: str) -> bool:
        surface = leika_page.get_by_role("option", name=option, exact=True)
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
        leika_page.keyboard.type("Sho")
        expect(leika_page.get_by_role("option", name=medium, exact=True)).to_have_count(0)
        assert menu_box()["width"] == pytest.approx(bounds["width"], abs=1)
    close_menu()

    _, bounds = open_menu("Wide")
    assert bounds["width"] == pytest.approx(512, abs=1)
    assert overflows(long)
    close_menu()


@pytest.mark.parametrize("searchable", [False, True])
def test_dropdown_refreshes_on_open(leika_server, leika_page, tmp_path, searchable):
    (tmp_path / "first").touch()
    dropdown = leika_server.gui.add_dropdown("Files", ("first",), searchable=searchable)
    opened, selected = [], []

    @dropdown.on_open
    async def refresh(event):
        opened.append((event.client_id, event.value))
        dropdown.options = sorted(path.name for path in tmp_path.iterdir())

    dropdown.on_update(lambda event: selected.append(event.value))
    trigger = find_gui_row(leika_page, "Files").locator(
        '[data-slot="combobox-trigger"]' if searchable else '[data-slot="select-trigger"]'
    )
    (tmp_path / "second").touch()
    trigger.click()
    second = leika_page.get_by_role("option", name="second", exact=True)
    expect(second).to_be_visible()
    assert dropdown.value == "first" and selected == []
    second.click()
    wait_until(lambda: selected == ["second"])
    assert len(opened) == 1 and opened[0][1] == "first"

    (tmp_path / "first").unlink()
    (tmp_path / "third").touch()
    trigger.focus()
    trigger.press("ArrowDown")
    expect(leika_page.get_by_role("option", name="third", exact=True)).to_be_visible()
    expect(leika_page.get_by_role("option", name="first", exact=True)).to_have_count(0)
    assert dropdown.value == "second" and selected == ["second"]
    assert len(opened) == 2 and opened[1][1] == "second"
    leika_page.keyboard.press("Escape")


def test_a_toggle_row_holds_one_or_many(leika_server, leika_page):
    """A row is one choice by default, or several with `multiple`; the value
    is the tuple of what is on."""
    one = leika_server.gui.add_toggle(("Bold", "Italic"), label="One", initial_value="Bold")
    many = leika_server.gui.add_toggle(("Grid", "Axes"), label="Many", multiple=True)
    clearable = leika_server.gui.add_toggle(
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


def test_text_can_be_read_only_and_rendered_as_markdown(leika_server, leika_page):
    prose = leika_server.gui.add_text(
        None, "## Heading\n\nWith **bold** in it.", editable=False, markdown=True, multiline=True
    )
    leika_server.gui.add_text("Status", "**ready**", editable=False)
    field = leika_server.gui.add_text("Name", "Ada")

    expect(leika_page.get_by_role("heading", name="Heading")).to_be_visible(timeout=15_000)
    expect(leika_page.locator("strong", has_text="bold")).to_be_visible()
    reading = leika_page.locator("[data-leika-text-reading]")
    expect(reading).to_have_count(2)
    assert reading.first.locator("input, textarea").count() == 0
    # Without `markdown`, markup is shown rather than interpreted.
    literal = find_gui_row(leika_page, "Status").locator("[data-leika-text-reading]")
    expect(literal).to_have_text("**ready**")
    # Tinted, unlike the editable box beside it.
    tint, plain = (
        locator.evaluate("el => getComputedStyle(el).backgroundColor")
        for locator in (literal, find_gui_input(leika_page, "Name"))
    )
    assert tint != plain, (tint, plain)
    assert tint != "rgba(0, 0, 0, 0)", tint

    prose.value = "### Later"
    expect(leika_page.get_by_role("heading", name="Later")).to_be_visible()
    find_gui_input(leika_page, "Name").fill("Grace")
    wait_until(lambda: field.value == "Grace")


def test_a_multiline_text_input_keeps_its_height_and_scrolls_its_own_text(leika_server, leika_page):
    """Sized to its content, a pasted page once made a 2618px box that pushed
    the controls below it off screen."""
    leika_server.gui.add_text("Note", "", multiline=True, rows=3)
    leika_server.gui.add_text("Body", "", multiline=True, rows=8)
    leika_server.gui.add_button("Run")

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


def test_a_list_is_edited_added_to_removed_from_and_reordered(leika_server, leika_page):
    """Each edit reports the whole list in its new order."""
    entries = leika_server.gui.add_list("Tags", ("alpha", "beta", "gamma"))
    boxes = leika_page.locator("[data-leika-list-entry]")
    rows = leika_page.locator("[data-leika-list-item]")
    expect(boxes).to_have_count(3)

    # The controls come out inside the box, which keeps its width.
    idle = box(boxes.first)
    rows.first.hover()
    assert box(boxes.first)["width"] == idle["width"]
    for control in ("[data-leika-list-grip]", "[data-leika-list-remove]"):
        bounds = box(leika_page.locator(control).first)
        assert idle["x"] <= bounds["x"], (control, bounds, idle)
        assert bounds["x"] + bounds["width"] <= idle["x"] + idle["width"] + 0.5
        assert idle["y"] <= bounds["y"] + 0.5
        assert bounds["y"] + bounds["height"] <= idle["y"] + idle["height"] + 0.5

    boxes.nth(0).fill("ALPHA")
    wait_until(lambda: entries.value == ("ALPHA", "beta", "gamma"))
    leika_page.locator("[data-leika-list-add]").click()
    wait_until(lambda: entries.value == ("ALPHA", "beta", "gamma", ""))
    rows.nth(1).hover()
    leika_page.get_by_label("Remove entry 2").click()
    wait_until(lambda: entries.value == ("ALPHA", "gamma", ""))

    # The carried entry's surface is checked every frame: it once faded in
    # again at each row it crossed, see-through for most of a drag.
    leika_page.evaluate(
        """() => {
            window.__leikaSeeThrough = 0;
            const tick = () => {
                const box = document.querySelector(
                    "[data-leika-list-carried] [data-leika-list-entry]",
                );
                if (box !== null) {
                    const paint = getComputedStyle(box).backgroundColor;
                    if (paint.includes("/") || paint === "rgba(0, 0, 0, 0)") {
                        window.__leikaSeeThrough += 1;
                    }
                }
                if (window.__leikaWatching) requestAnimationFrame(tick);
            };
            window.__leikaWatching = true;
            requestAnimationFrame(tick);
        }"""
    )
    rows.first.hover()
    grip_x, grip_y = center(leika_page.get_by_label("Reorder entry 1"))
    second_y = center(rows.nth(1))[1]
    last = box(rows.nth(2))
    leika_page.mouse.move(grip_x, grip_y)
    leika_page.mouse.down()
    # One row down means one row: an entry belongs to the row whose middle is
    # nearest, where it once changed rows half a row early.
    leika_page.mouse.move(grip_x, second_y, steps=6)
    leika_page.wait_for_timeout(250)
    # Nothing is reported until the entry lands.
    assert entries.value == ("ALPHA", "gamma", ""), entries.value
    carried = leika_page.locator("[data-leika-list-carried]")
    expect(carried).to_have_count(1)
    expect(carried.locator("[data-leika-list-entry]")).to_have_value("ALPHA")
    assert carried.evaluate("row => getComputedStyle(row).transform") != "none"
    assert carried.evaluate("row => Number(getComputedStyle(row).zIndex)") > 0
    surface = carried.locator("[data-leika-list-entry]").evaluate(
        "box => getComputedStyle(box).backgroundColor"
    )
    assert "/" not in surface and surface != "rgba(0, 0, 0, 0)", surface
    # The row it would land in has stepped aside.
    assert rows.nth(1).evaluate("row => getComputedStyle(row).transform") != "none"
    # Only the entry in hand shows its controls, not each row the cursor passes.
    assert showing_controls(leika_page) == ["ALPHA"]

    leika_page.mouse.move(grip_x, last["y"] + last["height"] / 2, steps=6)
    # Dragged past the end, it stops at the last row.
    leika_page.mouse.move(grip_x, last["y"] + 400, steps=4)
    assert abs(box(carried)["y"] - last["y"]) < 1.5
    leika_page.mouse.up()
    wait_until(lambda: entries.value == ("gamma", "", "ALPHA"))
    see_through = leika_page.evaluate(
        "() => { window.__leikaWatching = false; return window.__leikaSeeThrough; }"
    )
    assert see_through == 0, f"{see_through} frames of a see-through carried row"
    expect(carried).to_have_count(0)
    assert rows_at_rest(leika_page)

    # The keyboard moves an entry too, and its keys follow it to its new row.
    rows.nth(2).hover()
    leika_page.get_by_label("Reorder entry 3").click()
    leika_page.keyboard.press("ArrowUp")
    leika_page.mouse.move(0, 0)
    wait_until(lambda: entries.value == ("gamma", "ALPHA", ""))
    expect(leika_page.get_by_label("Reorder entry 2")).to_be_focused()
    assert rows_at_rest(leika_page)


def test_a_list_shows_its_controls_to_the_row_being_worked_on(leika_server, leika_page):
    """An entry's controls show on the row the pointer or the keys are working,
    on no other, and on none once both have gone elsewhere."""
    entries = leika_server.gui.add_list("Items", ("alpha", "beta", "gamma"))
    rows = leika_page.locator("[data-leika-list-item]")
    expect(rows).to_have_count(3)

    def look_away() -> None:
        leika_page.mouse.move(2.0, 2.0)
        leika_page.wait_for_timeout(150)

    rows.nth(1).hover()
    assert showing_controls(leika_page) == ["beta"]
    look_away()
    assert showing_controls(leika_page) == []

    # A drag leaves focus on the moved entry's grip, but the controls go with the cursor.
    rows.first.hover()
    grip = center(leika_page.get_by_label("Reorder entry 1"))
    drag(leika_page, grip, (grip[0], center(rows.nth(1))[1]))
    wait_until(lambda: entries.value == ("beta", "alpha", "gamma"))
    look_away()
    expect(leika_page.get_by_label("Reorder entry 2")).to_be_focused()
    assert showing_controls(leika_page) == []
    # An arrow key works the row, so it shows its controls without the cursor.
    leika_page.keyboard.press("ArrowUp")
    look_away()
    wait_until(lambda: entries.value == ("alpha", "beta", "gamma"))
    assert showing_controls(leika_page) == ["alpha"]

    # Tab out of a box lands on that row's grip, which shows itself.
    leika_page.get_by_label("Items entry 3").click()
    look_away()
    assert showing_controls(leika_page) == []
    leika_page.keyboard.press("Tab")
    expect(leika_page.get_by_label("Reorder entry 3")).to_be_focused()
    assert showing_controls(leika_page) == ["gamma"]
    leika_page.locator("[data-leika-list-add]").click()
    wait_until(lambda: entries.value == ("alpha", "beta", "gamma", ""))
    look_away()
    assert showing_controls(leika_page) == []

    # A focused box lifts itself over its neighbours, and once covered its own
    # controls, swallowing their clicks.
    leika_page.get_by_label("Items entry 2").click()
    leika_page.keyboard.type("!")
    wait_until(lambda: entries.value == ("alpha", "beta!", "gamma", ""))
    rows.nth(1).hover()
    leika_page.get_by_label("Remove entry 2").click()
    wait_until(lambda: entries.value == ("alpha", "gamma", ""))


def test_a_frozen_list_keeps_its_length_and_order(leika_server, leika_page):
    """Nothing can be added, removed or moved, but the text stays editable;
    ListInput.test.ts pins which controls are drawn."""
    entries = leika_server.gui.add_list("Fixed", ("read", "only"), frozen=True)
    boxes = leika_page.locator("[data-leika-list-entry]")
    expect(boxes).to_have_count(2)
    expect(leika_page.locator("[data-leika-list-add]")).to_have_count(0)
    boxes.nth(1).fill("edited")
    wait_until(lambda: entries.value == ("read", "edited"))

    entries.frozen = False
    expect(leika_page.locator("[data-leika-list-add]")).to_have_count(1)
    expect(leika_page.locator("[data-leika-list-grip]")).to_have_count(2)
