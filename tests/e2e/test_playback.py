from __future__ import annotations

from playwright.sync_api import expect

from .utils import box


def test_custom_playback_commands_shared_state_and_reconnect(leika_server, page, browser):
    bar = leika_server.gui.add_playback(duration=10, fps=10)
    events = []
    bar.on_update(events.append)
    page.goto(leika_server.url)
    play = page.get_by_role("button", name="Play", exact=True)
    pause = page.get_by_role("button", name="Pause", exact=True)
    seek = page.get_by_role("slider", name="Seek", exact=True)
    expect(play).to_be_visible()
    page.get_by_role("button", name="Next frame", exact=True).evaluate(
        "el => { for (let i = 0; i < 5; i++) el.click(); }"
    )
    expect(seek).to_have_attribute("aria-valuenow", "0.5")
    play.click()
    expect(pause).to_be_visible()
    assert bar.playing
    # The bar does not invent time while the application is busy.
    bar.buffering = True
    expect(page.get_by_role("status").filter(has_text="Preparing content")).to_be_attached()
    pause.click()
    expect(play).to_be_visible()
    assert bar.time == 0.5 and not bar.playing
    bar.buffering = False
    seek.focus()
    seek.press("End")
    expect(seek).to_have_attribute("aria-valuenow", "10")
    page.get_by_role("button", name="Previous frame", exact=True).click()
    expect(seek).to_have_attribute("aria-valuenow", "9.9")
    loop = page.get_by_role("button", name="Loop", exact=True)
    loop.click()
    expect(loop).to_have_attribute("aria-pressed", "false")
    speed = page.get_by_role("combobox", name="Playback speed", exact=True)
    speed.click()
    page.get_by_role("option", name="2×", exact=True).click()
    expect(speed).to_contain_text("2×")

    # Another browser shares the state, and a reload restores it.
    bar.update(time=3.2, playing=True)
    peer = browser.new_page()
    try:
        peer.goto(leika_server.url)
        expect(peer.get_by_role("slider", name="Seek", exact=True)).to_have_attribute(
            "aria-valuenow", "3.2"
        )
        peer.get_by_role("button", name="Pause", exact=True).click()
        expect(play).to_be_visible()
        page.reload()
        expect(seek).to_have_attribute("aria-valuenow", "3.2")
        assert not bar.playing and bar.speed == 2
        bar.disabled = True
        expect(play).to_be_disabled()
        bar.remove()
        expect(page.get_by_role("group", name="Playback", exact=True)).to_have_count(0)
    finally:
        peer.close()
    assert [e.state.time for e in events[:5]] == [0.1, 0.2, 0.3, 0.4, 0.5]


def test_playback_reconnect_after_replacing_duration(leika_server, page):
    bar = leika_server.gui.add_playback(duration=0, loop=True)
    bar.update(time=0, duration=0.85, fps=1 / 0.034, buffering=False)
    page.goto(leika_server.url)
    seek = page.get_by_role("slider", name="Seek", exact=True)
    page.get_by_role("button", name="Next frame", exact=True).click()
    expect(seek).to_have_attribute("aria-valuenow", "0.034")
    for duration in (10, 0.85):
        bar.update(time=0, duration=0, playing=False, buffering=True)
        bar.update(time=0, duration=duration, fps=1 / 0.034, buffering=False)
        bar.update(time=0, duration=duration)
    page.reload()
    expect(seek).to_have_attribute("aria-valuenow", "0")
    expect(seek).to_have_attribute("max", "0.85")
    page.get_by_role("button", name="Next frame", exact=True).click()
    expect(seek).to_have_attribute("aria-valuenow", "0.034")


def test_playback_rows_keep_their_layout_and_show_a_short_rate(leika_server, leika_page):
    """A rate shows at most three significant digits; loop, like seeking,
    waits for a timeline; and the time takes the width of the duration, so the
    seek bar holds its width as the time gains digits."""
    page = leika_page
    labeled = leika_server.gui.add_playback("Long run", duration=0, speed=25 / 30)
    bar = leika_server.gui.add_playback(duration=3600)
    speed = page.get_by_role("combobox", name="Long run playback speed", exact=True)
    expect(speed.locator('[data-slot="select-value"]')).to_have_text("0.833×")
    loop = page.get_by_role("button", name="Loop Long run", exact=True)
    expect(loop).to_be_disabled()
    labeled.update(duration=10)
    expect(loop).to_be_enabled()

    seek = page.get_by_role("slider", name="Seek", exact=True)
    track = page.get_by_role("group", name="Playback", exact=True).locator(
        '[data-slot="slider-track"]'
    )
    widths = set()
    for time in (0, 599, 600, 3599, 3600):
        bar.update(time=time)
        expect(seek).to_have_attribute("aria-valuenow", str(time))
        widths.add(box(track)["width"])
    assert len(widths) == 1, widths


def test_playback_controls_say_what_they_do_in_the_shells_tooltip(leika_server, leika_page):
    """The bar's buttons and speed show what they do in the shell's tooltip, as
    the header's icon buttons do, rather than in a native title."""
    page = leika_page
    leika_server.gui.add_playback(duration=10, fps=10)
    bar = page.get_by_role("group", name="Playback", exact=True)
    tooltip = page.locator('[data-slot="tooltip-content"][data-open]')
    expect(bar.get_by_role("button", name="Next frame", exact=True)).to_be_enabled()
    for role, name in (
        ("button", "Play"),
        ("button", "Previous frame"),
        ("button", "Next frame"),
        ("combobox", "Playback speed"),
        ("button", "Loop"),
    ):
        bar.get_by_role(role, name=name, exact=True).hover()
        expect(tooltip).to_have_text(name)
    expect(bar.locator("button[title], [role=combobox][title]")).to_have_count(0)
