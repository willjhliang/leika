import re

import pytest
from playwright.sync_api import expect

from .utils import (
    CLIP,
    GSTREAMER_PAUSED_SEEK,
    VIDEOS,
    box,
    expand_docked_panel,
    open_leika,
    wait_until,
)


def at_frame(frame: int) -> str:
    """Every video settled on a frame of the declared 10 fps; a paused group
    shows each frame from its middle."""
    return f"{VIDEOS}.every(v => !v.seeking && Math.floor(v.currentTime * 10) === {frame})"


def wait_for_videos(page, count: int, condition: str) -> None:
    page.wait_for_function(f"{VIDEOS}.length === {count} && {VIDEOS}.every(v => {condition})")


def seek_to_frame_5(page, seek) -> None:
    seek.focus()
    seek.press("Home")
    for _ in range(5):
        seek.press("ArrowRight")
    page.wait_for_function(at_frame(5))


def setup_group(server):
    controls = server.gui.add_playback(sync_group="episode")
    grid = server.panes.add_grid(columns=2)
    panes = [
        grid.add_video(CLIP, title=f"Camera {i}", sync_group="episode", fps=10) for i in range(4)
    ]
    return controls, panes


def assert_fits(bar) -> None:
    """The bar's controls fit its row with even gaps and a usable slider."""
    geometry = bar.evaluate("""el => {
        const row = el.getBoundingClientRect();
        const slider = el.querySelector('[data-slot="slider"]').getBoundingClientRect();
        const buttons = [...el.querySelectorAll('button')].map(b => b.getBoundingClientRect());
        const contents = [...el.querySelectorAll(
            'button, [role="combobox"], [data-slot="slider"], span.tabular-nums'
        )].map(item => {
            const content = item.querySelector(
                '[data-slot="slider-track"], [data-slot="select-value"], svg'
            );
            if (content) return content.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(item);
            return range.getBoundingClientRect();
        });
        return {sliderWidth: slider.width,
            gaps: contents.slice(1).map((item, i) => item.left - contents[i].right),
            fits: buttons.every(b => b.left >= row.left && b.right <= row.right &&
                b.top >= row.top && b.bottom <= row.bottom)};
    }""")
    assert geometry["sliderWidth"] >= 40, geometry
    assert geometry["fits"], geometry
    assert geometry["gaps"] == pytest.approx([12] * len(geometry["gaps"]), abs=0.5)


def test_shared_dock_controls_seek_step_and_rate(leika_page, leika_server):
    setup_group(leika_server)
    page = leika_page
    wait_for_videos(page, 4, "v.currentTime > .1 && !v.paused")
    # Members have no bar of their own; the panel's controls drive them.
    expect(page.get_by_role("group", name="Camera 0 playback", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Pause", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused)")
    seek = page.get_by_role("slider", name="Seek", exact=True)
    seek_to_frame_5(page, seek)
    page.get_by_role("button", name="Next frame", exact=True).click()
    page.wait_for_function(at_frame(6))
    page.get_by_role("button", name="Previous frame", exact=True).click()
    page.wait_for_function(at_frame(5))
    page.get_by_role("combobox", name="Playback speed", exact=True).click()
    page.get_by_role("option", name="2×", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.every(v => v.playbackRate === 2)")
    expect(seek).to_have_attribute("aria-valuenow", "0.5")


def test_a_member_pane_carries_its_groups_bar(leika_page, leika_server):
    controls = leika_server.gui.add_playback(sync_group="episode", visible=False, disabled=True)
    events = []
    controls.on_update(events.append)
    grid = leika_server.panes.add_grid(columns=2)
    first = grid.add_video(CLIP, title="Camera 0", sync_group="episode", fps=10, controls=True)
    grid.add_video(CLIP, title="Camera 1", sync_group="episode", fps=10)
    page = leika_page
    wait_for_videos(page, 2, "v.currentTime > .1 && !v.paused")
    # Only the member that asked carries a bar, and the hidden panel row shows none.
    bar = page.get_by_role("group", name="Camera 0 playback", exact=True)
    expect(bar).to_have_count(1)
    expect(page.get_by_role("group", name="Camera 1 playback", exact=True)).to_have_count(0)
    expect(page.get_by_role("group", name="Playback", exact=True)).to_have_count(0)
    # The bar drives every member.
    page.locator("video").nth(0).hover()
    bar.get_by_role("button", name="Pause Camera 0", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused)")
    seek_to_frame_5(page, bar.get_by_role("slider"))
    bar.get_by_role("button", name="Next frame Camera 0", exact=True).click()
    page.wait_for_function(at_frame(6))
    # The hidden, disabled panel bar still reports the timeline.
    page.wait_for_timeout(200)
    assert events and not events[-1].playing and int(events[-1].time * 10 + 1e-6) == 6
    # The bar moves to the panel live, and the group keeps its place.
    first.controls = False
    controls.visible = True
    expect(bar).to_have_count(0)
    panel_bar = page.get_by_role("group", name="Playback", exact=True)
    next_frame = panel_bar.get_by_role("button", name="Next frame", exact=True)
    expect(next_frame).to_be_disabled()
    controls.disabled = False
    next_frame.click()
    page.wait_for_function(at_frame(7))


def test_group_visibility_replacement_loop_and_client_isolation(
    leika_page, leika_server, browser_name
):
    if browser_name == "webkit":
        pytest.skip(GSTREAMER_PAUSED_SEEK)
    controls, panes = setup_group(leika_server)
    page = leika_page
    wait_for_videos(page, 4, "v.currentTime > .1")
    # Hiding the dock control does not own or stop playback.
    controls.visible = False
    page.wait_for_timeout(200)
    assert page.evaluate(f"{VIDEOS}.every(v => !v.paused)")
    panes[1].visible = False
    page.wait_for_function(f"{VIDEOS}[1].paused && !{VIDEOS}[0].paused")
    page.wait_for_timeout(150)
    panes[1].visible = True
    page.wait_for_function(f"""{VIDEOS}.every(v => !v.paused) &&
        Math.max(...{VIDEOS}.map(v => v.currentTime)) -
        Math.min(...{VIDEOS}.map(v => v.currentTime)) < .08""")
    controls.visible = True
    page.get_by_role("button", name="Pause", exact=True).click()
    other = page.context.new_page()
    try:
        other.goto(leika_server.url)
        wait_for_videos(other, 4, "v.currentTime > .1 && !v.paused")
        assert page.evaluate(f"{VIDEOS}.every(v => v.paused)")
    finally:
        other.close()
    # Replacing media resets the common time, preserving manual pause.
    panes[0].update(leika_server.register_http_asset(CLIP) + "?new=1")
    page.wait_for_function(
        f"{VIDEOS}.every(v => v.readyState >= 3 && v.paused && v.currentTime < .1)"
    )
    seek = page.get_by_role("slider", name="Seek", exact=True)
    seek.focus()
    seek.press("End")
    seek.press("ArrowLeft")
    page.get_by_role("button", name="Play", exact=True).click()
    page.wait_for_function(
        f"{VIDEOS}.every(v => v.currentTime > .15 && v.currentTime < .7 && !v.paused)"
    )
    page.get_by_role("button", name="Loop", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused && v.currentTime >= v.duration - .08)")


def test_loading_barrier_dock_collapse_and_membership_updates(
    leika_page, leika_server, browser_name
):
    if browser_name == "webkit":
        pytest.skip(GSTREAMER_PAUSED_SEEK)
    controls, panes = setup_group(leika_server)
    page = leika_page
    wait_for_videos(page, 4, "!v.paused")
    panes[2].loading = "Preparing next camera"
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused)")
    seek = page.get_by_role("slider", name="Seek", exact=True)
    time = float(seek.input_value())
    page.wait_for_timeout(200)
    assert abs(float(seek.input_value()) - time) < 0.02
    panes[2].loading = False
    page.wait_for_function(f"{VIDEOS}.every(v => !v.paused)")
    page.locator("[data-leika-panel-drag-space]").click()
    expect(page.locator("[data-leika-collapsed]")).to_have_count(1)
    page.wait_for_timeout(200)
    assert page.evaluate(f"{VIDEOS}.every(v => !v.paused)")
    expand_docked_panel(page)
    expect(page.locator("[data-leika-collapsed]")).to_have_count(0)
    panes[3].fps = 20
    expect(page.get_by_role("button", name="Next frame", exact=True)).to_have_count(0)
    panes[3].sync_group = None
    expect(page.get_by_role("button", name="Next frame", exact=True)).to_have_count(1)
    page.get_by_role("button", name="Pause", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.slice(0,3).every(v => v.paused) && !{VIDEOS}[3].paused")
    for pane in panes:
        pane.remove()
    expect(page.locator("video")).to_have_count(0)
    expect(page.get_by_role("button", name="Play", exact=True)).to_be_disabled()
    controls.remove()
    expect(page.get_by_role("group", name="Playback", exact=True)).to_have_count(0)


def test_dock_label_selects_standard_row_layout_without_resetting_playback(
    leika_page, leika_server
):
    controls, _ = setup_group(leika_server)
    leika_server.gui.add_text("Reference", "x")
    page = leika_page
    wait_for_videos(page, 4, "v.readyState >= 3")
    full = page.get_by_role("group", name="Playback", exact=True)
    full.get_by_role("button", name="Pause", exact=True).click()
    seek_to_frame_5(page, full.get_by_role("slider"))
    full.get_by_role("combobox").click()
    page.get_by_role("option", name="1.5×", exact=True).click()
    full.get_by_role("button", name="Loop", exact=True).click()
    expect(full.locator("span.tabular-nums")).to_have_attribute("title", re.compile("^0:00 / "))
    expect(full.get_by_role("button", name="Next frame", exact=True)).to_be_visible()
    assert box(full)["height"] == 32

    assert_fits(full)
    controls.label = "Timeline"
    compact = page.get_by_role("group", name="Timeline playback", exact=True)
    expect(compact.get_by_role("button", name="Play Timeline", exact=True)).to_be_visible()
    expect(compact.get_by_role("button")).to_have_count(2)  # Play and loop; speed is a combobox.
    expect(compact.locator("span.tabular-nums")).to_have_count(0)
    expect(compact.locator('[data-slot="select-value"]')).to_have_text("1.5×")
    expect(compact.get_by_role("button", name="Loop Timeline", exact=True)).to_have_attribute(
        "aria-pressed", "false"
    )
    labeled_row = compact.locator("xpath=ancestor::*[@data-leika-gui-row]")
    assert box(labeled_row)["height"] == 24
    assert box(compact)["x"] == box(page.get_by_role("textbox", name="Reference"))["x"]
    assert_fits(compact)
    compact.get_by_role("slider").focus()
    compact.get_by_role("slider").press("ArrowRight")
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused) && {at_frame(6)}")

    controls.label = None
    expect(full.get_by_role("button", name="Next frame", exact=True)).to_be_visible()
    expect(full.locator('[data-slot="select-value"]')).to_have_text("1.5×")
    expect(full.get_by_role("slider")).to_have_attribute("aria-valuenow", "0.6")
    assert box(full)["height"] == 32


def test_timeline_reports_each_browsers_presented_frames_and_steps(
    leika_page, leika_server, browser_name
):
    controls = leika_server.gui.add_playback(sync_group="episode")
    grid = leika_server.panes.add_grid(columns=2)
    for i in range(2):
        grid.add_video(CLIP, title=f"Camera {i}", sync_group="episode", fps=30)
    events = []
    controls.on_update(events.append)
    page = leika_page
    wait_for_videos(page, 2, "v.currentTime > .5")
    assert events[0].changed

    # Frames from once playback is under way: a group starting on a busy
    # machine can realign a member that lags, which steps its frame back, and
    # WebKit's media can play before it has a duration, whose arrival is a
    # change. A loaded browser presents fewer frames.
    under_way = len(events)

    def presented():
        return [e for e in events[under_way:] if e.playing and e.time > 0 and e.duration > 0]

    wait_until(lambda: len(presented()) > 5)
    playing = presented()
    assert len({e.client_id for e in events}) == 1
    assert all(e.duration == 2 and e.speed == 1 for e in playing)
    # Each frame is later than the last, except where the clip loops.
    times = [round(e.time * 30, 2) for e in playing]
    assert all(b.time > a.time or a.time - b.time > 1 for a, b in zip(playing, playing[1:])), times
    # Presented frames sit on the 30 fps grid; playback's own frames are not changes.
    assert all(abs(e.time * 30 - round(e.time * 30)) < 0.01 for e in playing)
    assert not any(e.changed for e in playing[1:])
    count = len(events)
    page.get_by_role("button", name="Pause", exact=True).click()
    page.wait_for_function(f"{VIDEOS}.every(v => v.paused)")
    page.wait_for_timeout(200)
    # The pause is a change; settling the paused frame afterwards is not.
    paused = [e for e in events[count:] if not e.playing]
    assert paused[0].changed and not any(e.changed for e in paused[1:])
    seek = page.get_by_role("slider", name="Seek", exact=True)
    seek.focus()
    count = len(events)
    seek.press("Home")
    wait_until(lambda: any(e.time == 0 and e.changed for e in events[count:]))
    page.wait_for_timeout(200)
    # The seek's frame is a change; settling it afterwards, as a member that a
    # loaded browser realigns does, is not.
    at_start = [e for e in events[count:] if e.time == 0]
    assert not at_start[0].playing and at_start[0].changed
    assert not any(e.changed for e in at_start[1:]), [(e.time, e.changed) for e in at_start]
    count = len(events)
    page.wait_for_timeout(300)
    assert len(events) == count  # A paused group sends nothing new.
    # A second browser reports its own timeline; removing the callback stops both.
    other = page.context.new_page()
    try:
        other.goto(leika_server.url)
        wait_for_videos(other, 2, "v.currentTime > .3")
        assert any(e.client_id != events[0].client_id and e.playing for e in events)
        controls.remove_update_callback()
        other.wait_for_timeout(200)
        count = len(events)
        other.wait_for_timeout(300)
        assert len(events) == count
    finally:
        other.close()

    # Frame steps move to consecutive frames, and each presents a new one.
    page.wait_for_function(f"{VIDEOS}[0].currentTime < 1 / 30 && !{VIDEOS}[0].seeking")
    # The frame each step presents, as requestVideoFrameCallback reports it:
    # Chromium at its start, to the microsecond, Firefox at the position
    # inside it that the step seeked to, and Playwright's WebKit a fixed
    # number of frames past that position.
    page.evaluate("""() => {
        const video = document.querySelector('video');
        window.presented = [];
        const record = (_, frame) => {
            window.presented.push(Math.floor((frame.mediaTime + 1e-6) * 30));
            video.requestVideoFrameCallback(record);
        };
        video.requestVideoFrameCallback(record);
    }""")
    step = page.get_by_role("button", name="Next frame", exact=True)
    positions, shown = [], []
    for _ in range(30):
        count = page.evaluate("window.presented.length")
        step.click()
        page.wait_for_function(
            f"window.presented.length > {count} && !{VIDEOS}[0].seeking", timeout=5_000
        )
        positions.append(page.evaluate(f"Math.floor({VIDEOS}[0].currentTime * 30)"))
        shown.append(page.evaluate("window.presented.at(-1)"))
    assert positions == list(range(1, 31))
    offset = shown[0] - positions[0] if browser_name == "webkit" else 0
    assert shown == [position + offset for position in positions]


def test_group_controls_hold_their_layout_while_the_page_loads(leika_server, page):
    """Until the displayed page tells the panel's row its videos' frame rate,
    the row holds the frame steps' places, disabled, so its seek bar never
    shrinks when the rate arrives."""
    row = leika_server.panes.add_row()
    for index in range(2):
        row.add_video(CLIP, title=f"Camera {index}", sync_group="episode", fps=10, autoplay=False)
    leika_server.gui.add_playback(sync_group="episode")
    page.add_init_script(
        """addEventListener("DOMContentLoaded", () => {
          const frames = (window.__leikaFrames = []);
          const tick = () => {
            if (window.__leikaFrames !== frames) return;
            const row = document.querySelector('[role="group"][aria-label="Playback"]');
            if (row !== null) frames.push([
              row.querySelectorAll('button[aria-label="Next frame"]').length,
              row.querySelector('[data-slot="slider-track"]').getBoundingClientRect().width,
            ]);
            requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        })"""
    )
    open_leika(page, leika_server.url)
    expect(page.get_by_role("button", name="Next frame", exact=True)).to_be_enabled()
    frames = page.evaluate("() => [window.__leikaFrames, (window.__leikaFrames = null)][0]")
    assert len(frames) > 0
    assert {tuple(frame) for frame in frames} == {tuple(frames[-1])}, frames
