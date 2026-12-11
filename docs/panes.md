# Panes

Panes are the workspace's content surfaces. Each belongs to one page and shows
a visualization you composed elsewhere: Leika carries it and gives it a place,
but does not draw it. Python declares the pages and panes, their content, and
where panes first appear; each viewer picks a page and arranges its panes, and
the browser saves those choices. See
[Architecture](architecture.md#workspace-ownership) for that split.

## Pages

Every server starts with a default page, named by `Server(label=...)` or `Main`.
`server.panes` and `server.gui` are that page's panes and control panel, the same
objects as `server.pages.default.panes` and `server.pages.default.gui`. Add pages
through `server.pages`:

```python
with leika.Server(workspace_id="run", label="Live signals") as server:
    server.panes.add_image(frame, pane_id="camera")
    server.gui.add_slider("Exposure", min=0.0, max=1.0, step=0.01, initial_value=0.5)

    analysis = server.pages.add("Analysis", page_id="analysis")
    analysis.panes.add_plotly(figure, pane_id="loss")
    analysis.gui.add_dropdown("Metric", options=("loss", "accuracy"))
```

With more than one page, a bar of tabs across the canvas switches between them,
by pointer or by arrow keys and Enter; with one, the control panel's header
shows its name. A page's `name` can change (`analysis.name = "Results"`); its
`page_id` is the stable identity its saved layout hangs on. Names and IDs are
unique per server, and `add()` generates UUIDs unless you pass IDs, which you
should for layouts that outlive a restart. Pane IDs are local to their page, and
`relative_to` and the layout helpers never cross pages.

Each viewer selects a page independently, and receives live pane payloads only
for that page. During a switch the previous view stays on screen, inert, until
the new page has replayed; see [Architecture](architecture.md#state-flow).

Each page's `gui` builds its own control panel: its controls, commands and
hotkeys show while the page is selected. On a page without controls the panel
keeps its place with an empty body, so the canvas does not shift between pages.
A container's `with` block directs only its own page's `gui`. Each client's
`client.gui` adds to that client's view of the default page. Modals,
notifications and `configure_theme` are workspace-wide.

## Pane types

| Call                                | Content                                    | Reach for it when                                  |
| ----------------------------------- | ------------------------------------------ | -------------------------------------------------- |
| {meth}`~leika.Panes.add_pane`       | Nothing yet                                | You reserve a slot before data is ready            |
| {meth}`~leika.Panes.add_image`      | A NumPy array, sent as PNG or JPEG         | You have pixels: a camera frame, a render          |
| {meth}`~leika.Panes.add_matplotlib` | A Matplotlib figure, sent as SVG           | You draw with Matplotlib and want the figure as is |
| {meth}`~leika.Panes.add_plotly`     | A Plotly figure, kept interactive          | The viewer should hover, zoom or pan               |
| {meth}`~leika.Panes.add_video`      | A video file or URL, played by the browser | You have recorded video, alone or synchronized     |
| {meth}`~leika.Panes.add_viser`      | A live [Viser](https://github.com/viser-project/viser) scene | You need 3D; Viser serves it and Leika embeds it |

Only `add_plotly` needs its library. `add_matplotlib` and `add_viser` are
duck-typed, on `savefig` and on `get_port()`/`get_host()`.

## Changing content

A pane's identity and place are independent of its content. Every handle has
`set_image`, `set_video`, `set_matplotlib`, `set_plotly`, `set_viser` and
`clear`, which take the settings of the matching `add_*` call:

```python
pane = server.panes.add_pane(pane_id="preview", title="Preview")
pane.set_video(video_path, sync_group="episode", fps=30)
pane.clear()                     # Blank: no player, no controls.
pane.set_image(frame)            # Same pane, same place.
```

A typed handle's `update()` replaces content of its own kind and keeps its
settings, also after `clear()`; after a switch to another kind, use `set_*` to
switch back. `clear()` releases image data, figures and Viser proxy routes, but
keeps the ID, layout, title, visibility and refresh bindings; it does not stop
a Viser server you own. Work still preparing earlier content raises rather than
publish over newer content. `remove()` ends the pane: later updates, and reads
other than `pane_id`, raise `RuntimeError`, and a second `remove()` only warns.

`title`, `visible` and `loading` can be set on any handle. A hidden pane leaves
the layout but keeps its renderer, so a Viser scene or a video's position
survives. Image, Matplotlib and Plotly handles also expose `image` or `figure`,
and assigning to it is `update()`.

### Loading and refresh

The loading overlay covers a pane without unmounting it: `True` shows the
indicator and a string adds status text. Pass `loading=` to `update()` or
`set_*` to change content and overlay in one message, so the new content
appears without an intermediate frame; `None` keeps the overlay:

```python
pane = server.panes.add_image(placeholder, loading="Rendering first frame")
pane.update(render(phase), loading=False)
```

When an input changes what a pane means, bind it with
{meth}`~leika.PaneHandle.invalidate_on`. The browser hides the pane as soon as
the edit is made, before throttling or the network, and shows content again
only once an update carries the receipt for the latest edit. The input's
callback must clear stale content synchronously, and background work must drop
obsolete results.

### Images

`frame` is an RGB or RGBA array of shape `(height, width, 3|4)`; floats are read
as 0 to 1 and integers as 0 to 255. RGB goes as JPEG (quality 85) and RGBA as
PNG unless `format=` says otherwise. The pane copies the array, so later
changes to it do not reach the pane; do not mutate it from another thread
during the call. `fit` overrides the viewer's own Image fit setting.

### Matplotlib figures

The figure travels as SVG exactly as `savefig` writes it, so the pane rescales
it crisply without a redraw. It is a picture: no hover or zoom, and the axes do
not reflow. A figure with very many marks is better sent through `add_plotly`
or rasterized into `add_image`. Leika holds the figure weakly; keep your own
reference to update it.

### Plotly figures

A figure with no template, or Plotly's stock one, follows each viewer's light
or dark theme, as GUI plots do; an explicit template is kept. For large
scatters, use `scattergl`. The pane keeps the figure's JSON, so later edits
need another `update()`, and its `figure` getter rebuilds a new figure each
time. The first Plotly figure queues Plotly's browser runtime once. Figures and
config are trusted input to Plotly, and can refer to external maps or images.

### Viser scenes

```python
viser_server = viser.ViserServer(host="127.0.0.1")
server.panes.add_viser(viser_server, title="Scene")
```

The pane embeds Viser's own client. Build controls with `server.gui` and change
`viser_server.scene` in their callbacks. Leika proxies a Viser server through
its own origin, behind the same password, so a tunnel or SSH forward needs only
Leika's port; bind Viser to `127.0.0.1`, since password-protected workspaces
refuse one listening elsewhere. Viser's own share requests are blocked. Leika
drops the route when the pane is removed or repointed; you still stop the Viser
server. A URL target is embedded directly, under its own access policy.

The iframe is unsandboxed, because Viser needs scripts, workers and storage,
and sends no referrer. A same-origin target has the Leika page's authority, so
embed only trusted Viser clients and URLs.

### Streaming

Each browser receives the bytes the application encoded. Leika waits for a
browser to receive each batch before sending the next, so queued updates
coalesce to the newest frame: a slow connection gets fewer frames, and never
slows another. `pane.has_viewers` is true while the pane is visible and some
browser shows its page; producers can skip routine work when it is false, but
should still publish content a viewer asked for.

Updates to a page nobody shows are kept by the server and replayed when a
viewer selects it, but are not sent to browsers on other pages. Page selection
does not pause your own rendering; produce updates on demand if you need that.

## Layout

By default a new pane splits off the right of the latest visible pane.
`add_row`, `add_column` and `add_grid` return groups with the same `add_*`
methods, whose panes divide their space equally; `relative_to` names the pane
the group's first pane splits off, and a row or column's `placement` picks the
edge:

```python
row = server.panes.add_row(relative_to="scene", placement="bottom")
grid = server.panes.add_grid(columns=2)
grid.add_image(frame, pane_id="field", title="Field")
grid.add_plotly(figure, pane_id="signal", title="Signal")
```

These are first-placement hints. Each page's saved layout, keyed by server URL,
`workspace_id` and `page_id`, wins on reload, and stable `pane_id`s let it find
its panes after a restart.

Each pane is a card whose header shows its kind, title and zoom button. Drag a
header onto another pane to rearrange: the center swaps the two, an edge splits
there. Or focus a header and press Shift and an arrow key to swap with the
nearest pane that way. Drag the gap between panes to resize; a focused divider
moves one step per arrow key, four with Shift. Boundaries snap to a 60 by 60
grid, so equal splits of two to six panes align at any aspect ratio, and dense
layouts grow the grid in multiples of 60 to keep each pane at least four
columns wide and three rows tall.

Each browser's settings offer two pane styles: Comfortable, with separate
rounded cards, 8px gaps and 32px headers; and Compact, with one square surface
divided by hairlines and 24px headers. With pane titles off, a header overlays
its content and appears on hover or focus.

### Zoom

Zoom fills the page's canvas with one pane: click the header's zoom button,
double-click the header, or press ⌘E (Ctrl+E elsewhere) with the pointer over
the pane or its header focused. Any of these, or Escape, restores the layout;
an open menu, popup or dialog takes Escape first. Keys typed inside an embedded
Viser scene stay in its frame, so click outside the scene, or use its header
button, to restore. These shortcuts and the palette's ⌘K and ⌘⇧P are reserved:
`add_command` rejects them as hotkeys. The other panes stay mounted, so Viser
and Plotly keep their state, and hidden videos pause and catch up when shown.
Rearranging waits until the zoom ends. Zoom is per page and per browser, never
saved, and ends when the zoomed pane is hidden or removed.

## Videos

`add_video` adds a browser-native player. Python publishes only the source; the
browser fetches the media over HTTP, so no frames pass through Python or the
websocket.

```python
pane = server.panes.add_video(Path("reach.mp4"), title="Reach")
pane.update(Path("grasp.mp4"), loading=False)
```

A local `Path` is served through `register_http_asset`: an immutable snapshot,
at most 64 MiB per file and 128 MiB per server. Serve larger collections from a
media server and pass absolute HTTP(S) or root-relative URLs. Browser codec
support applies, and assets answer single byte-range requests for seeking.

The playback bar appears while the pointer is over the pane, and stays on touch
devices: play and pause, seek, time, speed, loop and fullscreen, plus previous
and next frame when `fps=` gives the frame rate. Narrow panes show only elapsed
time. `controls=False` hides the bar. Autoplay is muted, as browsers require.
Offscreen players pause, and a manual pause survives returning to view. The
same URL keeps the playback position; a different one starts a new player.

### Shared playback

Videos that share a `sync_group` on the shown page play on one timeline in each
browser, which a dock control and the fullscreen overlays drive:

```python
server.gui.add_video_controls(sync_group="episode")
grid = server.panes.add_grid(columns=2)
for index in range(4):
    grid.add_video(Path(f"camera-{index}.mp4"), sync_group="episode", fps=30)
```

The timeline belongs to each viewer: other browsers keep their own. The first
member sets autoplay and looping, the longest clip sets the duration, and
shorter clips hold their last frame. Clips should share a time origin; Leika
infers no offsets. The same `fps` on every member enables frame stepping, which
pauses the group; a paused group shows each frame by seeking to its middle,
`(k + 0.5) / fps`, since a seek to a frame's start can present the one before.
This is time-based synchronization with drift correction, not
frame-simultaneous presentation.

The group waits for visible members to load, seek or buffer. Hidden members
pause and catch up; hiding them all, or the tab, freezes the clock. A media
error stops the group with an error status. A new source restarts the timeline,
keeping the viewer's pause, speed and loop. In a group, a pane's hover bar holds
only the fullscreen button. `pane.sync_group` and `pane.fps` are writable; set
`sync_group=None` on empty placeholders so they do not affect the duration, and
publish source, loading and membership changes together in `server.atomic()`.
{meth}`~leika.GuiApi.add_video_controls` describes the dock control's layouts.

### Following a group's timeline in Python

A timeline callback reports the frame each browser shows, for example to pose
a 3D scene beside the cameras. Browsers report only while a callback is
registered; {meth}`~leika.GuiVideoControlsHandle.on_timeline` lists when.
`event.changed` is true when a browser's timeline changed (it connected or
became visible, played, paused, sought, or changed rate, loop or duration),
rather than playback presenting its next frame. A scene shared by every browser
should follow the browser that changed its timeline most recently:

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

An event is about 120 bytes; a playing 30 fps group sends about 30 a second,
and a paused one none.

### Custom playback

The same bar can drive any Python content. Pass `duration` instead of a group:

```python
playback = server.gui.add_playback(duration=10, fps=30)

@playback.on_update
async def changed(event: leika.PlaybackEvent):
    print(event.action, event.state.time)  # An immutable snapshot of this command.
```

Python owns this clock: assign `playback.time` as content advances, or render
the state that `playback.advance(elapsed_seconds)` returns from your own loop.
See [the runnable example](../examples/custom_playback.py). `on_update` runs
after each accepted browser command (`play`, `pause`, `seek`, `step`, `speed`,
`loop`), with `event.value` holding the requested seek time, step direction or
speed. Seeks clamp to the duration, steps pause, and play at the end restarts
from zero. Assignments, `update()` and `advance()` never call `on_update`, so
publishing progress cannot loop back. Publish related changes together, as in
`playback.update(time=0, duration=5, playing=False)`; `duration=0` disables the
transport, and `buffering=True` announces preparation while pause and seek keep
working. Playback state follows the GUI's scope: shared on `server.gui`,
private on `client.gui`.
