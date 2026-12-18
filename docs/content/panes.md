---
title: Pages and panes
description: How pages partition a workspace, which pane types show which content, and how Python and the browser share their layout.
---

A workspace is a set of pages, each with its own panes and control panel. A
pane shows one visualization you made with another library. Python declares
the pages, the panes, their content and where each pane first appears. Each
viewer picks a page and arranges its panes, and the browser remembers both.

## Pages

Every server starts with a default page, `server.pages.default`, named by
`Server(label=...)` or `Main`; `server.panes` and `server.gui` are its panes and
control panel. Add pages through `server.pages`:

```python
with leika.Server(workspace_id="run", label="Live signals") as server:
    server.panes.add_image(frame, pane_id="camera")
    server.gui.add_slider("Exposure", min=0.0, max=1.0, step=0.01, initial_value=0.5)

    analysis = server.pages.add("Analysis", page_id="analysis")
    analysis.panes.add_plotly(figure, pane_id="loss")
    analysis.gui.add_dropdown("Metric", options=("loss", "accuracy"))
```

The control panel's header shows the selected page's name, and with more than
one page the name opens a menu of the pages. A page's controls, commands and
hotkeys apply only while it is selected; modals, notifications and
`configure_theme` are workspace-wide.

Each viewer selects pages independently and receives pane updates only for the
page it shows. On selection the server replays the page's latest state. Until
it has, the page you switched from stays on screen, inert, except that
switching straight back to a page shows its cached copy at once. Selecting a
page does not pause your own rendering.

Each browser saves a page's arrangement under the server URL, `workspace_id`
and `page_id`, and finds its panes by `pane_id`, which is local to its page.
Pass stable IDs, rather than the generated UUIDs, when arrangements should
survive a restart; page names and pane titles can change freely. An ID and a
`workspace_id` are nonempty, at most 1,024 UTF-16 code units, and not
`__proto__`, `prototype` or `constructor`.

## Pane types

| Call                                | Content                                    | Reach for it when                                  |
| ----------------------------------- | ------------------------------------------ | -------------------------------------------------- |
| [`add_pane()`](leika.Panes.add_pane)       | Nothing yet                                | You reserve a slot before data is ready            |
| [`add_image()`](leika.Panes.add_image)      | A NumPy array, sent as PNG or JPEG         | You have pixels: a camera frame, a render          |
| [`add_matplotlib()`](leika.Panes.add_matplotlib) | A Matplotlib figure, sent as SVG           | You draw with Matplotlib and want the figure as is |
| [`add_plotly()`](leika.Panes.add_plotly)     | A Plotly figure, kept interactive          | The viewer should hover, zoom or pan               |
| [`add_video()`](leika.Panes.add_video)      | A video file or URL, played by the browser | You have recorded video, alone or synchronized     |
| [`add_viser()`](leika.Panes.add_viser)      | A live [Viser](https://github.com/viser-project/viser) scene | You need 3D; Viser serves it and Leika embeds it |

Only `add_plotly` needs its library; `add_matplotlib` and `add_viser` accept
any object with `savefig`, or with `get_port()` and `get_host()`. Leika does not
restyle a Matplotlib figure, so give it a transparent face and mid-gray ink to
read in both themes. For large Plotly scatters, use `scattergl`.

An image or video pane is sized by its `fit`: `"fit"` shows all of it,
`"fill"` covers the pane and crops the rest, and `"stretch"` stretches it to the
pane's shape. With `fit=None`, the default, each viewer's Content fit setting
chooses. A Matplotlib figure always fits, since cropping or stretching a plot
would distort its axes.

## Changing content

A pane keeps its ID and place while its content changes. Every handle's `set_*`
methods and `clear()` switch its renderer, and a typed handle's `update()`
replaces content of its own kind:

```python
pane = server.panes.add_pane(pane_id="preview", title="Preview", loading="Rendering…")
pane.set_image(frame, loading=False)  # Content and overlay change in one message.
pane.set_video(video_path, sync_group="episode", fps=30)
pane.clear()
```

A hidden pane leaves the layout but keeps its renderer, so a Viser scene or a
video's position survives. A Viser scene keeps the light or dark theme it
loaded in, since Viser has no way to change it live. When an input changes what a pane means, bind it
with [`invalidate_on()`](leika.PaneHandle.invalidate_on) so the browser hides stale content
the moment the input changes; it shows the pane again with the first update
after the edit, or with what it already has once the callback returns. Updates waiting for a slow browser coalesce to
the newest, so it gets fewer frames and never slows another, and producers can
skip routine work while `pane.has_viewers` is false.

## Layout

By default a new pane splits off the right of the latest visible pane.
`add_row`, `add_column` and `add_grid` return groups with the same `add_*`
methods, whose panes divide their space equally. `relative_to` names the pane
the group's first pane splits off, and a row or column's `placement` picks the
edge:

```python
row = server.panes.add_row(relative_to="scene", placement="bottom")
grid = server.panes.add_grid(columns=2)
grid.add_image(frame, pane_id="field", title="Field")
grid.add_plotly(figure, pane_id="signal", title="Signal")
```

These place panes only the first time; after that the viewer's saved
arrangement wins. Reset panes, in the command palette (⌘K or Ctrl+K), returns
the selected page's panes to where Python placed them and restores a zoomed
pane, in that browser alone.

A pane's title, in a pill, and a round zoom button sit over the top of its
content; an untitled pane, such as an `add_pane` slot, has a round grip in
place of the pill. The title and zoom button show while the pointer is over
the pane, while keyboard focus is anywhere in it, and always on touch screens;
the Pane titles setting keeps them shown. Screen readers call an untitled pane
by its kind and number on the page, such as "Image 2". The Style setting
chooses Comfortable, separate rounded cards, or Compact, one surface divided by
hairlines with shorter title pills.

Drag a title onto the middle of another pane to swap the two, or onto one of
its edges to move the dragged pane to that side of it; a focused title swaps
with its neighbor on Shift and an arrow key. Drag the gap between panes to
resize them, or focus it and use the arrow keys, with Shift for bigger steps.
Boundaries snap to a grid that aligns equal splits of two to six panes.

Zoom fills the page with one pane: click its zoom button, double-click its
title, or press ⌘E (Ctrl+E elsewhere) with the pointer over it or its title
focused. Any of these, or Escape, restores the layout. Keys typed inside a
Viser scene stay in its frame, so click outside it first. The other panes stay
mounted while hidden, so Viser and Plotly keep their state and videos catch up
when shown. Zoom belongs to the page and the browser, and is never saved.

## Videos

`add_video` adds a browser-native player. Python publishes only the source and
the browser fetches the media over HTTP, so no frames pass through Python or
the websocket. Leika serves a local `Path` itself, up to 64 MiB a file and
128 MiB in all, evicting the oldest beyond that; serve larger files and
collections from a media server and pass their URLs.

A lone video has a playback bar over the bottom of its pane, with play and
pause, seek, the time and duration, speed and loop, plus previous and next
frame when `fps=` gives the frame rate; a narrowing pane drops the duration,
the frame steps, speed, the time and then loop.
Like the pane's title, it shows on hover, on keyboard focus and always on touch
screens, and stays while its speed menu is open; the Pane titles setting does
not keep it shown, and `controls=False` hides it. A video that cannot play says
so in its pane in place of the bar. The same URL keeps the playback position; a
different one starts a new player.

### Shared playback

Videos that share a `sync_group` on the shown page play on one timeline in each
browser, driven by a playback bar in the panel,
[`add_playback(sync_group=...)`](leika.GuiApi.add_playback), rather than a bar
of their own:

```python
server.gui.add_playback(sync_group="episode")
grid = server.panes.add_grid(columns=2)
for index in range(4):
    grid.add_video(Path(f"camera-{index}.mp4"), sync_group="episode", fps=30)
```

To keep the controls with the videos instead, give one member `controls=True`:
its pane carries the group's bar, which drives every member as the panel's row
does. A group can have both, and `controls` and the row's `visible` change live,
so a page can move the bar between the panel and a pane.

Clips should share a time origin, and shorter ones hold their last frame. The
group waits for visible members that are loading, seeking or buffering; hidden
members pause and catch up, and a media error stops the group. A new source
restarts the timeline but keeps the viewer's pause, speed and loop.
Synchronization corrects drift over time; it does not present frames
simultaneously. Set `sync_group=None` on empty placeholders so they do not
affect the duration, and publish source, loading and membership changes
together inside `server.atomic()`.

The bar's `on_update` reports the frame each browser shows, for example to
pose a 3D scene beside the cameras. It reports while the bar is hidden or
disabled, so a group whose bar is on a pane can register one on a hidden bar
(`visible=False`). A playing 30 fps group sends about 30 events of
120 bytes a second, and a paused one none. A scene shared by every browser
should follow the one that changed its timeline most recently:

```python
bar = server.gui.add_playback(sync_group="episode")
following: int | None = None


@bar.on_update
def follow(event: leika.PlaybackEvent) -> None:
    global following
    if event.changed:
        following = event.client_id
    if event.client_id == following:
        print(round(event.time * 30))  # The presented frame of a 30 fps clip.
```

### Custom playback

The same bar can drive content that Python renders. Pass a `duration` instead
of a group, and publish the clock as content advances, as in
[the runnable example](../../examples/custom_playback.py):

```python
playback = server.gui.add_playback(duration=10, fps=30)


@playback.on_update
async def changed(event: leika.PlaybackEvent):
    print(event.time, event.playing)
```

`on_update` runs after each browser command, with the state it left, never for
your own assignments or `advance()`, so publishing progress cannot loop back.
Seeks clamp to the duration, steps pause, and play at the end restarts from
zero. On a group's bar, `time`, `duration`, `playing`, `speed`, `loop`, `fps`
and `buffering` stay at their defaults: assigning any of them, or calling
`advance()`, raises `ValueError`.
