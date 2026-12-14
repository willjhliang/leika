import pytest
from playwright.sync_api import expect

from .utils import CLIP, GSTREAMER_PAUSED_SEEK, VIDEOS, box, open_leika, wait_for_scheme


def wait_for_video(page, condition: str) -> None:
    page.wait_for_function(f"(v => v && ({condition}))(document.querySelector('video'))")


def test_video_live_replay_seek_player_identity_and_visibility(leika_page, leika_server):
    pane = leika_server.panes.add_video(CLIP, pane_id="video", title="Task")
    video = leika_page.locator("video")
    expect(video).to_have_count(1)
    wait_for_video(leika_page, "v.currentTime > .1")
    video.evaluate("v => { window.originalVideo = v; }")
    leika_page.get_by_role("button", name="Pause Task", exact=True).click()
    seek = leika_page.get_by_role("slider", name="Seek Task", exact=True)
    seek.focus()
    seek.press("Home")
    for _ in range(8):
        seek.press("ArrowRight")
    wait_for_video(leika_page, "v.paused && !v.seeking && Math.abs(v.currentTime - .8) < .1")
    pane.title = "Renamed task"
    pane.update(CLIP)
    expect(video).to_have_attribute("aria-label", "Renamed task")
    assert video.evaluate(
        "v => v === window.originalVideo && v.paused && Math.abs(v.currentTime - .8) < .1"
    )
    # A newly connecting browser replays the same declaration.
    other = leika_page.context.new_page()
    try:
        other.goto(leika_server.url)
        wait_for_video(other, "v.currentTime > .1")
        expect(other.locator("video")).to_have_attribute("aria-label", "Renamed task")
    finally:
        other.close()

    # A manual pause survives hiding the pane.
    pane.visible = False
    expect(video).not_to_be_visible()
    pane.visible = True
    expect(video).to_be_visible()
    leika_page.wait_for_timeout(300)
    assert video.evaluate("v => v === window.originalVideo && v.paused")
    pane.remove()
    expect(video).to_have_count(0)


def test_a_playing_video_resumes_when_its_pane_shows_again(leika_page, leika_server, browser_name):
    if browser_name == "webkit":
        pytest.skip(GSTREAMER_PAUSED_SEEK)
    pane = leika_server.panes.add_video(CLIP, pane_id="video", title="Task")
    wait_for_video(leika_page, "v.currentTime > .1")
    pane.visible = False
    wait_for_video(leika_page, "v.paused")
    pane.visible = True
    wait_for_video(leika_page, "!v.paused")


def test_grid_players_are_independent_and_controls_optional(leika_page, leika_server):
    page = leika_page
    grid = leika_server.panes.add_grid(columns=2)
    first = grid.add_video(CLIP, pane_id="first", title="First")
    second = grid.add_video(CLIP, pane_id="second", title="Second", controls=False)
    page.wait_for_function(f"{VIDEOS}.length === 2 && {VIDEOS}.every(v => v.currentTime > .1)")
    videos = page.locator("video")
    expect(page.get_by_role("group", name="Second playback")).to_have_count(0)
    page.evaluate(f"window.players = {VIDEOS}")
    videos.nth(0).hover()
    page.get_by_role("button", name="Pause First", exact=True).click()
    seek = page.get_by_role("slider", name="Seek First", exact=True)
    seek.focus()
    seek.press("Home")
    for _ in range(5):
        seek.press("ArrowRight")
    page.get_by_role("combobox", name="First playback speed", exact=True).click()
    page.get_by_role("option", name="0.5×", exact=True).click()
    wait_for_video(page, "v.paused && !v.seeking && Math.abs(v.currentTime - .5) < .1")
    wait_for_video(page, "v.playbackRate === .5")

    # Updating one pane leaves both players, and the other one's state, alone.
    first.update(CLIP, loading=False)
    second.title = "Other title"
    page.wait_for_timeout(300)
    assert page.evaluate(f"{VIDEOS}.every((v, i) => v === window.players[i])")
    assert videos.nth(0).evaluate("v => v.paused && Math.abs(v.currentTime - .5) < .1")
    assert videos.nth(1).evaluate("v => !v.paused && !v.controls && v.playbackRate === 1")
    assert box(videos.nth(0))["x"] < box(videos.nth(1))["x"]
    # Changing one source replaces only that player's media instance.
    second.update(leika_server.register_http_asset(CLIP) + "?replacement=1")
    page.wait_for_function("document.querySelectorAll('video')[1] !== window.players[1]")
    assert videos.nth(0).evaluate("v => v === window.players[0] && v.paused")


def test_video_compact_controls(leika_page, leika_server):
    page = leika_page
    pane = leika_server.panes.add_video(CLIP, title="Task", autoplay=False, loop=False, fps=10)
    video = page.locator("video")
    bar = page.get_by_role("group", name="Task playback", exact=True)
    play = page.get_by_role("button", name="Play Task", exact=True)
    seek = page.get_by_role("slider", name="Seek Task", exact=True)
    wait_for_video(page, "v.readyState >= 2")
    video.evaluate("v => { window.originalVideo = v; }")
    assert not video.evaluate("v => v.controls")
    page.mouse.move(-1, -1)
    expect(bar).to_have_css("opacity", "0")
    video.hover()
    expect(bar).to_have_css("opacity", "1")
    bar.hover()
    expect(bar).to_have_css("opacity", "1")
    play.click()
    wait_for_video(page, "!v.paused")
    page.get_by_role("button", name="Pause Task", exact=True).click()
    wait_for_video(page, "v.paused")

    # Clicking a control must not pin the bar open through retained focus,
    # but keyboard focus in it shows it.
    expect(play).to_be_focused()
    video.hover()
    expect(bar).to_have_css("opacity", "1")
    page.mouse.move(-1, -1)
    expect(bar).to_have_css("opacity", "0")
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Previous frame Task", exact=True)).to_be_focused()
    expect(bar).to_have_css("opacity", "1")
    seek.press("Home")
    seek.press("ArrowRight")
    wait_for_video(page, "Math.floor(v.currentTime * 10) === 1")
    track = box(bar.locator('[data-slot="slider-track"]'))
    page.mouse.click(track["x"] + track["width"] * 0.75, track["y"] + track["height"] / 2)
    wait_for_video(page, "Math.abs(v.currentTime / v.duration - .75) < .1")
    assert video.evaluate("v => v.paused")

    # The open speed menu keeps the bar it hangs from.
    page.get_by_role("combobox", name="Task playback speed", exact=True).click()
    page.mouse.move(-1, -1)
    expect(bar).to_have_css("opacity", "1")
    page.get_by_role("option", name="2×", exact=True).click()
    video.hover()
    expect(bar).to_have_css("opacity", "1")
    wait_for_video(page, "v.playbackRate === 2")
    pane.title = "Renamed"
    pane.update(CLIP)
    expect(
        page.get_by_role("combobox", name="Renamed playback speed").locator(
            '[data-slot="select-value"]'
        )
    ).to_have_text("2×")
    assert video.evaluate("v => v === window.originalVideo && v.paused && v.playbackRate === 2")

    # Independent videos expose the same stepping and loop controls as groups.
    seek = page.get_by_role("slider", name="Seek Renamed", exact=True)
    seek.focus()
    seek.press("Home")
    page.get_by_role("button", name="Next frame Renamed", exact=True).click()
    wait_for_video(page, "Math.floor(v.currentTime * 10) === 1")
    page.get_by_role("button", name="Previous frame Renamed", exact=True).click()
    wait_for_video(page, "v.currentTime < .1")
    loop = page.get_by_role("button", name="Loop Renamed", exact=True)
    expect(loop).to_have_attribute("aria-pressed", "false")
    loop.click()
    expect(loop).to_have_attribute("aria-pressed", "true")
    loop.click()


def test_an_ended_video_plays_again_from_its_start(leika_page, leika_server, browser_name):
    if browser_name == "webkit":
        pytest.skip(GSTREAMER_PAUSED_SEEK)
    page = leika_page
    leika_server.panes.add_video(CLIP, title="Task", autoplay=False, loop=False, fps=10)
    video = page.locator("video")
    wait_for_video(page, "v.readyState >= 2")
    # Finish seeking before a native play request; seeks may pause the decoder.
    video.evaluate("""async v => {
        v.currentTime = v.duration - .1;
        await new Promise(resolve => v.addEventListener('seeked', resolve, {once:true}));
        await v.play();
    }""")
    wait_for_video(page, "v.ended")
    play = page.get_by_role("button", name="Play Task", exact=True)
    play.focus()
    play.press("Space")
    wait_for_video(page, "!v.paused && !v.ended")


def test_video_touch_controls(leika_page, leika_server):
    leika_server.panes.add_video(CLIP, title="Touch", autoplay=False)
    context = leika_page.context.browser.new_context(
        viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True
    )
    try:
        page = context.new_page()
        page.goto(leika_server.url)
        expect(page.get_by_role("group", name="Touch playback", exact=True)).to_have_css(
            "opacity", "1"
        )
        page.get_by_role("button", name="Play Touch", exact=True).tap()
        wait_for_video(page, "!v.paused")
        page.get_by_role("button", name="Pause Touch", exact=True).tap()
        wait_for_video(page, "v.paused")
    finally:
        context.close()


def test_a_lone_video_that_cannot_play_says_so_in_place_of_its_bar(leika_page, leika_server):
    """The pane's status overlay, as an alert, says why; the bar, which could
    do nothing, is gone."""
    leika_server.panes.add_video(
        "http://127.0.0.1:9/missing.mp4", pane_id="broken", title="Broken", fps=10
    )
    pane = leika_page.locator('[data-viewport-pane="broken"]')
    alert = pane.get_by_role("alert")
    expect(alert).to_have_text(
        "Could not play this video. Check its URL and browser codec support."
    )
    expect(leika_page.get_by_role("group", name="Broken playback")).to_have_count(0)
    # It covers the pane, its message centered, clear of the title row.
    card, text = box(pane), box(alert.locator("span"))
    assert box(alert) == card
    assert abs(text["y"] + text["height"] / 2 - card["y"] - card["height"] / 2) <= 1
    title = box(pane.locator("[data-viewport-pane-title]"))
    assert text["y"] > title["y"] + title["height"]


def test_a_narrow_lone_video_bar_sheds_controls_it_has_no_room_for(leika_page, leika_server):
    """As its pane narrows, the bar drops the duration, frame steps, speed, time
    and loop in turn, so every control it keeps fits inside the pane."""
    page = leika_page
    leika_server.panes.add_video(CLIP, pane_id="video", title="Clip", fps=10, autoplay=False)
    bar = page.get_by_role("group", name="Clip playback", exact=True)
    expect(page.get_by_role("button", name="Next frame Clip", exact=True)).to_be_enabled()
    content = page.locator('[data-viewport-pane-content="video"]')
    controls = bar.locator("button, [role=combobox]")
    clock = bar.locator('span[title*=" / "]')
    kept = {}
    for width in (320, 250, 230, 190, 140, 90):
        # The bar's container queries read the content box's width.
        content.evaluate("(element, width) => { element.style.width = `${width}px`; }", width)
        shown = [control for control in controls.all() if control.is_visible()]
        kept[width] = [control.get_attribute("aria-label") for control in shown]
        if clock.is_visible():
            kept[width].append("time")
        right = box(content)["x"] + width
        assert all(box(control)["x"] + box(control)["width"] <= right for control in shown)
    play, speed, loop = "Play Clip", "Clip playback speed", "Loop Clip"
    full = [play, "Previous frame Clip", "Next frame Clip", speed, loop, "time"]
    assert kept == {
        320: full,
        250: full,
        230: [play, speed, loop, "time"],
        190: [play, loop, "time"],
        140: [play, loop],
        90: [play],
    }


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [1440, 1080])
def test_video_control_hover_geometry(leika_page, leika_server, theme, width):
    page = leika_page
    leika_server.gui.configure_theme(theme=theme)
    grid = leika_server.panes.add_grid(columns=3)
    for i in range(3):
        grid.add_video(CLIP, title=f"Task {i}", autoplay=False)
    page.set_viewport_size({"width": width, "height": 700})
    wait_for_scheme(page, theme)
    video = page.locator("video").first
    bar = page.get_by_role("group", name="Task 0 playback", exact=True)
    video.hover()
    expect(bar).to_have_css("opacity", "1")
    controls = [
        bar.get_by_role("button", name="Play Task 0", exact=True),
        bar.get_by_role("combobox"),
        bar.get_by_role("button", name="Loop Task 0", exact=True),
    ]
    backgrounds = []
    for control in controls:
        control.hover()
        # Read the hover color once its transition ends, however busy the machine.
        page.wait_for_function("e => e.getAnimations().length === 0", arg=control.element_handle())
        backgrounds.append(
            control.evaluate("""e => {
            const r = e.getBoundingClientRect(), s = getComputedStyle(e);
            const padded = s.backgroundClip === 'padding-box';
            const insetTop = padded ? parseFloat(s.borderTopWidth) : 0;
            const insetBottom = padded ? parseFloat(s.borderBottomWidth) : 0;
            return {boxHeight: r.height, paintedTop: r.top + insetTop,
                paintedHeight: r.height - insetTop - insetBottom,
                color: s.backgroundColor, radius: s.borderTopLeftRadius};
        }""")
        )
    # Equal outer heights alone miss backgrounds painted over transparent borders.
    assert backgrounds[0] == backgrounds[1] == backgrounds[2], backgrounds
    # The hover tint fills the control, as the shell's round tints do.
    assert backgrounds[0]["boxHeight"] == backgrounds[0]["paintedHeight"] == 24
    for rate in (1, 0.25):
        video.evaluate("(v, rate) => { v.playbackRate = rate; }", rate)
        expect(controls[1].locator('[data-slot="select-value"]')).to_have_text(f"{rate}×")
        gaps = bar.evaluate("""bar => {
            const box = selector => bar.querySelector(selector).getBoundingClientRect();
            const play = box('button svg');
            const track = box('[data-slot="slider-track"]');
            const time = document.createRange();
            time.selectNodeContents(bar.querySelector('span[aria-hidden="true"]'));
            const text = time.getBoundingClientRect();
            const speedText = box('[data-slot="select-value"]');
            const loop = box('button[aria-label^="Loop"] svg');
            return [track.left - play.right, text.left - track.right,
                speedText.left - text.right, loop.left - speedText.right];
        }""")
        assert gaps == pytest.approx([12] * len(gaps), abs=0.5), gaps


@pytest.mark.parametrize("style", ["comfortable", "compact"])
def test_a_lone_video_bar_is_raised_like_the_pane_title(leika_server, page, style):
    """The bar is the title pill's height in either style, on the same
    raised surface, and as far from the pane's bottom as the title is from
    its top."""
    page.add_init_script(
        f"localStorage.setItem('leika.settings.v4', JSON.stringify({{style: '{style}'}}))"
    )
    open_leika(page, leika_server.url)
    leika_server.panes.add_video(CLIP, pane_id="video", title="Task", autoplay=False)
    pane = page.locator('[data-viewport-pane="video"]')
    bar = page.get_by_role("group", name="Task playback", exact=True).locator("> div")
    title = page.locator('[data-viewport-pane-handle="video"]')
    expect(bar).to_be_visible()
    page.mouse.move(1, 1)

    def look(element) -> dict[str, str]:
        return element.evaluate(
            """e => { const s = getComputedStyle(e);
            return {height: s.height, background: s.backgroundColor, shadow: s.boxShadow}; }"""
        )

    assert look(bar) == look(title)
    assert look(title)["height"] == ("28px" if style == "comfortable" else "24px")
    card, pill, strip = box(pane), box(title), box(bar)
    assert pill["y"] - card["y"] == card["y"] + card["height"] - strip["y"] - strip["height"]
    assert pill["x"] - card["x"] == strip["x"] - card["x"]
