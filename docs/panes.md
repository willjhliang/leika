# Pages and panes

A workspace is a set of pages, each with its own panes and control panel. A
pane shows one visualization you made elsewhere; Leika carries it and gives it
a place. Python declares the pages, the panes, their content and where each
pane first appears. Each viewer picks a page and arranges its panes, and the
browser remembers both.

## Pages

Every server starts with a default page, named by `Server(label=...)` or
`Main`. `server.panes` and `server.gui` are its panes and control panel, the
same objects as `server.pages.default.panes` and `server.pages.default.gui`.
Add pages through `server.pages`:

```python
with leika.Server(workspace_id="run", label="Live signals") as server:
    server.panes.add_image(frame, pane_id="camera")
    server.gui.add_slider("Exposure", min=0.0, max=1.0, step=0.01, initial_value=0.5)

    analysis = server.pages.add("Analysis", page_id="analysis")
    analysis.panes.add_plotly(figure, pane_id="loss")
    analysis.gui.add_dropdown("Metric", options=("loss", "accuracy"))
```

With more than one page, tabs across the top switch between them, by pointer or
by arrow keys and Enter. A page's controls, commands and hotkeys apply only
while it is selected; modals, notifications and `configure_theme` are
workspace-wide. Each viewer selects pages independently and receives pane
updates only for the page it shows. The server keeps every page's latest state
and replays it when a viewer selects the page, and the previous page stays on
screen, inert, until it has. Selecting a page does not pause your own
rendering.

Each browser saves a page's arrangement under the server URL, `workspace_id`
and `page_id`, and finds its panes by `pane_id`, which is local to its page.
Pass stable IDs, rather than the generated UUIDs, when arrangements should
survive a restart; page names and pane titles can change freely. An ID and a
`workspace_id` are nonempty, at most 1,024 UTF-16 code units, and not
`__proto__`, `prototype` or `constructor`.

## Pane types

| Call                                | Content                                    | Reach for it when                                  |
| ----------------------------------- | ------------------------------------------ | -------------------------------------------------- |
| {meth}`~leika.Panes.add_pane`       | Nothing yet                                | You reserve a slot before data is ready            |
| {meth}`~leika.Panes.add_image`      | A NumPy array, sent as PNG or JPEG         | You have pixels: a camera frame, a render          |
| {meth}`~leika.Panes.add_matplotlib` | A Matplotlib figure, sent as SVG           | You draw with Matplotlib and want the figure as is |
| {meth}`~leika.Panes.add_plotly`     | A Plotly figure, kept interactive          | The viewer should hover, zoom or pan               |
| {meth}`~leika.Panes.add_video`      | A video file or URL, played by the browser | You have recorded video, alone or synchronized     |
| {meth}`~leika.Panes.add_viser`      | A live [Viser](https://github.com/viser-project/viser) scene | You need 3D; Viser serves it and Leika embeds it |

Only `add_plotly` needs its library; `add_matplotlib` and `add_viser` accept
any object with `savefig`, or with `get_port()` and `get_host()`. Leika does not
restyle a Matplotlib figure, so give it a transparent face and mid-gray ink to
read in both themes. For large Plotly scatters, use `scattergl`.

## Changing content

A pane keeps its ID and place while its content changes. Every handle has
`set_image`, `set_video`, `set_matplotlib`, `set_plotly`, `set_viser` and
`clear`, which take the settings of the matching `add_*` call, and a typed
handle's `update()` replaces content of its own kind:

```python
pane = server.panes.add_pane(pane_id="preview", title="Preview", loading="Rendering")
pane.set_image(frame, loading=False)  # Content and overlay change in one message.
pane.set_video(video_path, sync_group="episode", fps=30)
pane.clear()
```

`title`, `visible` and `loading` can be set on any handle. A hidden pane leaves
the layout but keeps its renderer, so a Viser scene or a video's position
survives. When an input changes what a pane means, bind it with
{meth}`~leika.PaneHandle.invalidate_on` so the browser hides stale content the
moment the input changes.

Updates waiting for a slow browser coalesce to the newest, so it gets fewer
frames and never slows another. `pane.has_viewers` is true while the pane is
visible and some browser shows its page; producers can skip routine work while
it is false.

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
arrangement wins. Each pane is a card whose header shows its kind, title and
zoom button. Drag a header onto another pane to rearrange: the center swaps
the two, and an edge splits there. A focused header swaps with its neighbor on
Shift and an arrow key. Drag the gap between panes to resize them, or focus it
and use the arrow keys, with Shift for bigger steps. Boundaries snap to a grid
that aligns equal splits of two to six panes.

The Pane style setting chooses Comfortable, separate rounded cards, or
Compact, one surface divided by hairlines with shorter headers. With Pane
titles off, a header overlays its content and appears on hover or focus.

Zoom fills the page with one pane: click its zoom button, double-click its
header, or press ⌘E (Ctrl+E elsewhere) with the pointer over it or its header
focused. Any of these, or Escape, restores the layout. Keys typed inside a
Viser scene stay in its frame, so click outside it first. The other panes stay
mounted while hidden, so Viser and Plotly keep their state and videos catch up
when shown. Zoom belongs to the page and the browser, and is never saved.

## Videos

`add_video` adds a browser-native player. Python publishes only the source, and
the browser fetches the media over HTTP, so no frames pass through Python or
the websocket. Serve collections larger than the HTTP asset cache from a media
server and pass their URLs.

The playback bar appears while the pointer is over the pane, and stays on touch
devices: play and pause, seek, speed, loop and fullscreen, plus previous and
next frame when `fps=` gives the frame rate. `controls=False` hides it. The
same URL keeps the playback position; a different one starts a new player.

### Shared playback

Videos that share a `sync_group` on the shown page play on one timeline in each
browser, driven by {meth}`~leika.GuiApi.add_video_controls` and the fullscreen
overlays:

```python
server.gui.add_video_controls(sync_group="episode")
grid = server.panes.add_grid(columns=2)
for index in range(4):
    grid.add_video(Path(f"camera-{index}.mp4"), sync_group="episode", fps=30)
```

Each viewer has its own timeline. Clips should share a time origin, and
shorter ones hold their last frame. The group waits for visible members that
are loading, seeking or buffering; hidden members pause and catch up, and a
media error stops the group. A new source restarts the timeline but keeps the
viewer's pause, speed and loop. Synchronization corrects drift over time; it
does not present frames simultaneously. Set `sync_group=None` on empty
placeholders so they do not affect the duration, and publish source, loading
and membership changes together inside `server.atomic()`.

A timeline callback reports the frame each browser shows, for example to pose a
3D scene beside the cameras. A scene shared by every browser should follow the
one that changed its timeline most recently:

```python
controls = server.gui.add_video_controls(sync_group="episode")
following: int | None = None

@controls.on_timeline
def follow(event: leika.VideoTimelineEvent) -> None:
    global following
    if event.changed:
        following = event.client_id
    if event.client_id == following:
        print(round(event.time * 30))  # The presented frame of a 30 fps clip.
```

A playing 30 fps group sends about 30 events of 120 bytes a second, and a
paused one none.

### Custom playback

The same bar can drive content that Python renders. Pass a `duration` instead
of a group, and publish the clock as content advances:

```python
playback = server.gui.add_playback(duration=10, fps=30)

@playback.on_update
async def changed(event: leika.PlaybackEvent):
    print(event.action, event.state.time)
```

`on_update` runs after each browser command, never for your own assignments,
so publishing progress cannot loop back. Seeks clamp to the duration, steps
pause, and play at the end restarts from zero. See
[the runnable example](../examples/custom_playback.py) and
{class}`~leika.GuiPlaybackHandle`.
