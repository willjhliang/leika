from __future__ import annotations

import re

import imageio.v3 as iio
from playwright.sync_api import Locator, Page, expect

from .utils import box, center, drag, find_gui_row, open_leika, touch_drag, wait_until


def trigger(page: Page, label: str) -> Locator:
    return find_gui_row(page, label).locator("[data-leika-color-trigger]")


def open_picker(page: Page, label: str, *, keyboard: bool = False) -> Locator:
    if keyboard:
        trigger(page, label).focus()
        trigger(page, label).press("Enter")
    else:
        trigger(page, label).click()
    popover = page.locator("[data-leika-color-popover]:visible")
    expect(popover).to_be_visible()
    return popover


def choose_format(page: Page, picker: Locator, name: str) -> None:
    picker.locator("[data-leika-color-format]").click()
    page.get_by_role("option", name=name).click()


def click_selection_corner(selection: Locator) -> None:
    """Click the saturated, bright top-right corner of the selection block."""
    selection.click(position={"x": box(selection)["width"] - 8, "y": 8})


def test_rgb_picker_keyboard_canvas_formats_server_sync_and_disabled_state(gui, leika_page):
    color = gui.add_color("Plot color", initial_value=(10, 20, 30))
    gui.add_color("Disabled color", initial_value=(40, 50, 60), disabled=True)
    accent = gui.add_color("Accent", initial_value=(38, 38, 38))

    plot_trigger = trigger(leika_page, "Plot color")
    expect(plot_trigger).to_have_attribute("data-slot", "popover-trigger")
    expect(plot_trigger).to_have_attribute("aria-expanded", "false")
    popover = open_picker(leika_page, "Plot color", keyboard=True)
    expect(popover).to_have_attribute("data-slot", "popover-content")
    picker = popover.locator("[data-leika-color-picker]")
    selection = picker.locator("[data-leika-color-selection]")
    hue = picker.get_by_role("slider", name="Hue")
    expect(picker).to_have_attribute("data-slot", "color-picker")
    expect(selection).to_be_focused()
    expect(hue).to_have_attribute("min", "0")
    expect(hue).to_have_attribute("max", "360")
    expect(picker.get_by_role("slider", name="Opacity")).to_have_count(0)

    outputs = picker.locator("[data-leika-color-output]")
    expect(outputs).to_have_count(1)
    expect(outputs.first).to_have_value("#0A141E")
    expect(outputs.first).not_to_have_attribute("readonly", "")
    outputs.first.fill("#3478F6")
    wait_until(lambda: color.value == (52, 120, 246))
    expect(plot_trigger).to_contain_text("rgb(52, 120, 246)")
    # An invalid entry is flagged, not sent, and Escape restores the value.
    outputs.first.fill("#invalid")
    expect(outputs.first).to_have_attribute("aria-invalid", "true")
    assert color.value == (52, 120, 246)
    outputs.first.press("Escape")
    expect(outputs.first).to_have_value("#3478F6")
    color.value = (10, 20, 30)
    expect(outputs.first).to_have_value("#0A141E")

    choose_format(leika_page, picker, "RGB")
    expect(outputs).to_have_count(3)
    for index, channel in enumerate(("10", "20", "30")):
        expect(outputs.nth(index)).to_have_value(channel)
    for index, channel in enumerate(("52", "120", "246")):
        outputs.nth(index).fill(channel)
    wait_until(lambda: color.value == (52, 120, 246))
    outputs.nth(2).press("Enter")

    # Three-digit channels fit their boxes.
    color.value = (255, 255, 255)
    for index in range(3):
        expect(outputs.nth(index)).to_have_value("255")
        assert outputs.nth(index).evaluate("e => parseFloat(getComputedStyle(e).width)") >= 48

    color.value = (10, 20, 30)
    expect(outputs.first).to_have_value("10")
    selection.focus()
    selection.press("Shift+ArrowRight")
    wait_until(lambda: color.value != (10, 20, 30))
    color.value = (1, 2, 3)
    for index, channel in enumerate(("1", "2", "3")):
        expect(outputs.nth(index)).to_have_value(channel)
    expect(plot_trigger).to_contain_text("rgb(1, 2, 3)")

    selection.press("Escape")
    expect(popover).to_be_hidden()
    expect(plot_trigger).to_be_focused()
    expect(plot_trigger).to_have_attribute("aria-expanded", "false")
    expect(trigger(leika_page, "Disabled color")).to_be_disabled()
    expect(find_gui_row(leika_page, "Disabled color")).to_have_attribute("data-disabled", "true")

    # Hue is picker state: a gray has none to recover, and hue 360 is the red
    # of hue 0, so a slider reading its position off the RGB was dead on grays
    # and jumped to the far left at the far right.
    accent_picker = open_picker(leika_page, "Accent")
    hue = accent_picker.get_by_role("slider", name="Hue")
    expect(hue).to_have_attribute("aria-valuenow", "0")
    hue.focus()
    for _ in range(5):
        hue.press("ArrowRight")
    expect(hue).to_have_attribute("aria-valuenow", "5")
    assert accent.value == (38, 38, 38)
    # Saturating keeps the hue chosen on the gray.
    click_selection_corner(accent_picker.locator("[data-leika-color-selection]"))
    wait_until(lambda: accent.value[0] > accent.value[2])
    expect(hue).to_have_attribute("aria-valuenow", "5")
    hue.press("End")
    expect(hue).to_have_attribute("aria-valuenow", "360")
    slider = accent_picker.locator('[data-leika-color-slider="hue"]')
    track = box(slider.locator('[data-slot="slider-track"]'))
    assert box(slider.locator('[data-slot="slider-thumb"]'))["x"] > track["x"] + track["width"] / 2
    wait_until(lambda: accent.value[0] > 200 and accent.value[1] < 40)
    hue.press("Escape")
    expect(accent_picker).to_be_hidden()

    # The format is a stored preference, returning to the default HEX too.
    picker = open_picker(leika_page, "Plot color")
    for name in ("HSL", "HEX"):
        choose_format(leika_page, picker, name)
        leika_page.reload()
        picker = open_picker(leika_page, "Plot color")
        expect(picker.locator("[data-leika-color-format]")).to_contain_text(name)

    # Disabled mid-drag, the canvas stops editing the color.
    selection = picker.locator("[data-leika-color-selection]")
    area = box(selection)
    x, y = area["x"] + area["width"] / 2, area["y"] + area["height"] / 2
    leika_page.mouse.move(x, y)
    leika_page.mouse.down()
    leika_page.mouse.move(x + 10, y + 5)
    wait_until(lambda: color.value != (1, 2, 3))
    color.disabled = True
    expect(selection).to_have_attribute("aria-disabled", "true")
    leika_page.wait_for_timeout(150)
    sent, shown = color.value, plot_trigger.inner_text()
    leika_page.mouse.move(area["x"] + 5, area["y"] + area["height"] - 5)
    leika_page.wait_for_timeout(200)
    leika_page.mouse.up()
    assert plot_trigger.inner_text() == shown
    assert color.value == sent
    # Nor do its arrow keys, while the area keeps focus.
    selection.focus()
    selection.press("Shift+ArrowRight")
    leika_page.wait_for_timeout(200)
    assert plot_trigger.inner_text() == shown
    assert color.value == sent


def test_reset_restores_the_declared_color_in_every_mount(gui, leika_page):
    color = gui.add_color("Tint", initial_value=(10, 20, 30))
    reset = leika_page.locator("[data-leika-color-reset]")
    expect(trigger(leika_page, "Tint")).to_contain_text("rgb(10, 20, 30)")
    expect(reset).to_have_count(0)
    color.value = (200, 100, 50)
    expect(reset).to_be_visible()
    # A round icon button, bare until hovered, as is the eyedropper.
    picker = open_picker(leika_page, "Tint")
    for button in (reset, picker.locator("[data-leika-color-eyedropper]")):
        expect(button).to_have_css("background-color", "rgba(0, 0, 0, 0)")
        expect(button).to_have_css("border-top-color", "rgba(0, 0, 0, 0)")
    picker.press("Escape")

    # Mounted again, or in a reloaded page, it still knows the declared color.
    color.visible = False
    expect(trigger(leika_page, "Tint")).to_have_count(0)
    color.visible = True
    expect(reset).to_be_visible()
    leika_page.reload()
    expect(reset).to_be_visible()
    reset.click()
    wait_until(lambda: color.value == (10, 20, 30))
    expect(reset).to_have_count(0)


def test_rgba_picker_canvas_alpha_formats_geometry_and_opacity_preservation(gui, leika_page):
    page = leika_page
    gui.configure_theme(theme="dark")
    page.wait_for_function('() => document.documentElement.classList.contains("dark")')
    color = gui.add_color("Surface tint", initial_value=(10, 20, 30, 128))
    page.set_viewport_size({"width": 240, "height": 700})
    popover = open_picker(page, "Surface tint")
    bounds = box(popover)
    assert bounds["x"] >= -0.5
    assert bounds["x"] + bounds["width"] <= 240.5

    picker = popover.locator("[data-leika-color-picker]")
    selection = picker.locator("[data-leika-color-selection]")
    selection_thumb = picker.locator("[data-leika-color-selection-thumb]")
    hue = picker.get_by_role("slider", name="Hue")
    opacity = picker.get_by_role("slider", name="Opacity")
    output = picker.locator("[data-leika-color-output]")
    expect(selection_thumb).to_be_visible()
    expect(opacity).to_have_attribute("min", "0")
    expect(opacity).to_have_attribute("max", "100")
    assert box(selection)["width"] >= bounds["width"] - 34
    expect(output.first).to_have_value("#0A141E")
    expect(output.nth(1)).to_have_value("50")

    # The block's gradients are sized to one box and painted into a larger one;
    # with CSS's default `repeat`, each edge showed the opposite edge's color.
    # Only the dark theme's translucent border lets it show. Take the mean
    # brightness of each outermost edge, on its middle half, clear of the
    # rounded corners: brightness runs up from the bottom and saturation right
    # from white.
    pixels = iio.imread(selection.screenshot(), extension=".png")[:, :, :3]
    height, width = pixels.shape[:2]
    top = pixels[0, width // 4 : -width // 4].mean()
    bottom = pixels[-1, width // 4 : -width // 4].mean()
    left = pixels[height // 4 : -height // 4, 0].mean()
    right = pixels[height // 4 : -height // 4, -1].mean()
    assert top > bottom + 40, (top, bottom)
    assert left > right + 40, (left, right)

    # The thumbs show their colors, and share the selection thumb's outline.
    hue_thumb = hue.locator("xpath=parent::*")
    expect(hue_thumb).to_have_css("background-color", "rgb(0, 128, 255)")
    expect(opacity.locator("xpath=parent::*")).to_have_css(
        "background-color", "rgba(10, 20, 30, 0.5)"
    )
    outline = "element => getComputedStyle(element).borderTopColor"
    assert selection_thumb.evaluate(outline) == hue_thumb.evaluate(outline)
    # The opacity track is the color's gradient over a checkerboard.
    track = picker.locator('[data-leika-color-slider="alpha"] [data-slot="slider-track"]')
    background = track.evaluate("element => getComputedStyle(element).backgroundImage")
    assert "linear-gradient" in background
    assert "10, 20, 30" in background
    assert "url(" in background

    for field in (output.first, output.nth(1)):
        expect(field).not_to_have_attribute("readonly", "")
    output.nth(1).fill("25")
    wait_until(lambda: color.value == (10, 20, 30, 64))
    output.nth(1).press("Enter")
    color.value = (10, 20, 30, 128)
    expect(output.nth(1)).to_have_value("50")

    choose_format(page, picker, "CSS")
    expect(output).to_have_count(1)
    output.first.fill("rgba(12, 34, 56, 0.25)")
    wait_until(lambda: color.value == (12, 34, 56, 64))
    output.first.press("Enter")
    color.value = (10, 20, 30, 128)
    choose_format(page, picker, "HEX")
    expect(output).to_have_count(2)
    expect(output.first).to_have_value("#0A141E")

    def drag_slider(name: str, start: float, end: float) -> None:
        bar = box(picker.locator(f'[data-leika-color-slider="{name}"]'))
        y = bar["y"] + bar["height"] / 2
        drag(
            page,
            (bar["x"] + bar["width"] * start, y),
            (bar["x"] + bar["width"] * end, y),
            steps=5,
        )

    drag_slider("hue", 0.2, 0.8)
    expect(hue).to_have_value(re.compile(r"^(?:2[7-9][0-9]|300)(?:\.\d+)?$"))
    wait_until(lambda: color.value[:3] != (10, 20, 30))
    assert color.value[3] == 128
    drag_slider("alpha", 0.2, 0.75)
    expect(opacity).to_have_value(re.compile(r"^(?:7[0-9]|80)(?:\.\d+)?$"))
    wait_until(lambda: 175 <= color.value[3] <= 205)

    # Hue and canvas changes preserve the alpha channel.
    color.value = (10, 20, 30, 128)
    expect(output.first).to_have_value("#0A141E")
    wait_until(lambda: color.value == (10, 20, 30, 128))
    hue.focus()
    hue.press("Home")
    click_selection_corner(selection)
    wait_until(lambda: color.value[0] >= 225 and color.value[1] <= 25 and color.value[2] <= 25)
    selected_rgb = color.value[:3]
    assert color.value[3] == 128
    opacity.focus()
    opacity.press("Home")
    wait_until(lambda: color.value == (*selected_rgb, 0))

    choose_format(page, picker, "HSL")
    expect(output).to_have_count(4)
    expect(output.first).to_have_value("0")
    expect(output.nth(3)).to_have_value("0")
    color.value = (3, 4, 5, 200)
    expect(output.nth(3)).to_have_value("78")
    choose_format(page, picker, "HEX")
    expect(output.first).to_have_value("#030405")
    expect(output.nth(1)).to_have_value("78")


def test_a_finger_drags_the_color_area(leika_server, page):
    """The area keeps a touch gesture from the browser's scroll."""
    color = leika_server.gui.add_color("Tint", initial_value=(200, 40, 40))
    context = page.context.browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    try:
        phone = open_leika(context.new_page(), leika_server.url)
        trigger(phone, "Tint").tap()
        area = phone.locator("[data-leika-color-selection]:visible")
        expect(area).to_be_visible()
        bounds = box(area)
        start = (bounds["x"] + bounds["width"] * 0.2, bounds["y"] + bounds["height"] * 0.2)
        end = (bounds["x"] + bounds["width"] * 0.8, bounds["y"] + bounds["height"] * 0.7)
        touch_drag(phone, start, end)
        thumb = center(phone.locator("[data-leika-color-selection-thumb]:visible"))
        assert abs(thumb[0] - end[0]) < 3 and abs(thumb[1] - end[1]) < 3, (thumb, end)
        wait_until(lambda: color.value != (200, 40, 40))
    finally:
        context.close()
