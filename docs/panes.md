# Panes

Panes are the workspace's content surfaces. Each pane belongs to one named page
and relays a visualization you composed elsewhere: Leika transports it and
gives it a place to live, but does not draw it for you.

Python declares which pages and panes exist, what the panes contain, and where
they should first appear. Each viewer chooses a page and arranges its panes in
the browser. Those choices are persisted locally. See
[Architecture](architecture.md#workspace-ownership) for how that ownership is
split.

## Pages

Every server begins with a default page. It is named `Main` unless
`Server(label=...)` supplies another name; the server itself has no separate
visualization-wide title. `server.panes` is the default page's pane API, the
same object as `server.pages.default.panes`, and `server.gui` is its GUI, the
same object as `server.pages.default.gui`.

Add more pages through `server.pages`, and place panes and controls through
the returned page's `panes` and `gui` APIs:

```python
with leika.Server(workspace_id="run", label="Live signals") as server:
    server.panes.add_image(frame, pane_id="camera")
    server.gui.add_slider("Exposure", min=0.0, max=1.0, step=0.01, initial_value=0.5)

    analysis = server.pages.add("Analysis", page_id="analysis")
    analysis.panes.add_plotly(figure, pane_id="loss")
    analysis.gui.add_dropdown("Metric", options=("loss", "accuracy"))
```

A page's `name` labels its tab. A server with more than one page shows a bar of
page tabs across the top of the canvas, and viewers switch pages there with the
pointer or the arrow keys and Enter; with a single page there is no bar, and the
control panel's header shows the page's name. A page's `page_id` is the stable
identity used for browser persistence, so renaming a page does not discard its
layout. Page names and IDs are each unique within a server:

```python
analysis.name = "Results"
```

Pass explicit `page_id` values when layouts should survive a Python restart;
otherwise `add()` generates UUIDs. Pane IDs are local to their page, so two
pages may both contain a pane called `summary`, but `relative_to` and the layout
helpers never cross a page boundary.

The selected page is browser-local: viewers can look at different pages of the
same running server, and their selections are restored independently. Pages
scope pane payload transport as well as pane layouts: a browser receives live
pane payloads only for its selected page. During a switch the previous view
stays on screen, inert, until the new page has replayed; see
[Architecture](architecture.md#state-flow).

Each page also has its own control panel. A page's `gui` builds it the way
`server.gui` builds the default page's: its controls, and the commands its
command palette and hotkeys offer, show while a viewer has that page selected,
so switching pages switches both the panes and the controls. On a page without
controls the panel keeps its place with an empty body, so the canvas does not
shift between pages. A container's `with` block directs
only its own page's `gui`, so fill a folder through the `gui` that created it.
Each client's `client.gui` adds to that client's view of the default page.
Modals, notifications, and `configure_theme` are workspace-wide, whichever
page's `gui` creates them.

## Pane types

| Call                                | Content                                                         | Reach for it when                                                |
| ----------------------------------- | --------------------------------------------------------------- | ---------------------------------------------------------------- |
| {meth}`~leika.Panes.add_pane` | Empty, ready for any content | Reserve a slot before data is available |
| {meth}`~leika.Panes.add_image`      | A NumPy array, encoded as PNG or JPEG                           | You have pixels: a camera frame, a render, a rasterized plot     |
| {meth}`~leika.Panes.add_matplotlib` | A matplotlib figure, relayed as SVG                             | You already draw with matplotlib and want the figure as-is       |
| {meth}`~leika.Panes.add_plotly`     | A Plotly figure, kept interactive                               | The viewer should hover, zoom, or pan the chart                  |
| {meth}`~leika.Panes.add_video` | A saved video file or HTTP URL | You want local or synchronized browser playback |
| {meth}`~leika.Panes.add_viser`      | A live [viser](https://github.com/viser-project/viser) 3D scene | You need a 3D scene; viser serves it and Leika embeds its client |

Only `add_plotly` requires its library to be installed. `add_matplotlib` and
`add_viser` are duck-typed -- on `savefig` and on `get_port()`/`get_host()`
respectively -- so neither matplotlib nor viser is a Leika dependency.

### Empty panes and changing content

A pane's identity and arrangement are independent of its content. Reserve a
slot with `add_pane()` on `server.panes`, a row, column, or grid:

```python
pane = server.panes.add_pane(pane_id="preview", title="Preview")
pane.set_video(video_path, sync_group="episode", fps=30)
pane.clear()                     # Blank, with no video player or controls.
pane.set_image(frame)            # Same pane and browser arrangement.
```

Every pane handle supports `set_image`, `set_video`, `set_matplotlib`,
`set_plotly`, `set_viser`, and `clear`. The setters take the renderer settings
from the corresponding `add_*` method; title, visibility and placement stay
with the pane. `loading=None` preserves the current overlay; pass
`loading=False` to reveal prepared content in the same change.

A typed handle's `update` changes content of its own kind:

```python
video = server.panes.add_video(video_path, sync_group="episode", fps=30)
video.update(next_video_path)
video.clear()
video.update(next_video_path)    # Restores the previous video settings.
```

Clearing releases source data and renderer resources while keeping the pane's
ID, layout, title, visibility, and input refresh bindings. An empty pane shows
only its card, header and optional loading overlay. It belongs to no playback
group. Replacing or clearing Viser unregisters its proxy route;
you still own the Viser server itself. Immutable HTTP assets remain subject to
the server's bounded asset cache.

Preparation that was already running for the previous content raises if it
tries to publish after replacement or removal. Applications still own selection
revisions for work they start outside Leika. A typed handle's `update` restores
its renderer after clearing; after switching to another kind, use `set_*` to
switch back explicitly. `remove()` permanently removes the pane itself.

### Images

```python
server.panes.add_image(frame, pane_id="camera", title="Live image", fit="fill")
```

`frame` is an RGB or RGBA array of shape `(height, width, 3|4)`. RGB is sent as
JPEG and RGBA as PNG unless you pass `format=` yourself.

Floating-point arrays are read as 0 to 1 and integer arrays as 0 to 255.
`add_image()`, `update()`, and an `image` assignment copy the array, so later
changes to it do not reach the pane; do not mutate it from another thread while
the call runs.

### matplotlib figures

```python
figure, axes = plt.subplots()
axes.plot(x, y)
pane = server.panes.add_matplotlib(figure, title="Loss")
```

The figure travels as SVG, so resizing the pane rescales it crisply without
asking Python to redraw. It is a _picture_ of a figure: no hover, no zoom, and
the axes do not reflow to the pane's shape. Reach for `add_plotly` when the
viewer needs to interact, or rasterize into `add_image` when a figure holds so
many marks that one SVG element per mark gets expensive.

Leika keeps only a weak reference to the source figure. Retain the figure
yourself while you need to read or update it through the handle; if it is
collected, the rendered SVG remains visible but the handle cannot reconstruct
the source object.

### Plotly figures

```python
server.panes.add_plotly(figure, config={"displayModeBar": False})
```

A figure that never had a template assigned picks up one matched to the
viewer's light or dark theme; an explicit template is left alone. GUI plots
from `server.gui.add_plotly` follow the same rule. For large scatters, Plotly's
own `scattergl` traces render on the GPU.

Plotly figures and configuration are trusted server-authored input to Plotly
itself, and can refer to external maps or images through Plotly's schemas.

The first Plotly figure queues Plotly's browser runtime once; browsers that
connect later receive it with the rest of the workspace.

Adding or assigning a figure stores its serialized JSON, so later changes to
the figure reach the pane only when you assign it again. The handle's `figure`
getter rebuilds a fresh, independent figure on each read.

### viser scenes

```python
viser_server = viser.ViserServer(host="127.0.0.1")
server.panes.add_viser(viser_server, title="Scene")
```

The pane embeds viser's own client, with its orbit controls and gizmos intact.
Build the controls with Leika's `server.gui.add_*` and mutate
`viser_server.scene` from their callbacks, and the Leika dock drives the 3D
scene. Server-object targets use a same-origin route through Leika. The same
password protects the embedded client, assets, and WebSocket, and SSH or public
tunnels need only Leika's port. Bind Viser to `127.0.0.1`; password-protected
workspaces reject Viser objects listening on a non-loopback interface.

Leika removes the route and closes its connections when the pane is removed or
repointed. You still own the Viser server and should stop it when finished.
Viser's independent sharing messages are blocked through the embedded route.
Explicit URL targets remain direct embeds and keep their own access policy.

The iframe is intentionally unsandboxed because the Viser client requires
scripts, workers, and storage, and it uses a no-referrer policy. Cross-origin
same-origin-policy isolation helps, but a same-origin target has the Leika
page's authority. Embed only trusted Viser clients and absolute URLs.

## Updating a pane

Every `add_*` call returns a handle. `update()` replaces the content and keeps
the pane's identity, title, and the viewer's arrangement:

```python
pane = server.panes.add_image(render(0.0))
while True:
    pane.update(render(phase))
```

Every pane also has a loading overlay. `True` shows the standard indicator, a
string adds status text, and `False` hides it. Set `loading` directly when only
the status changes:

```python
pane.loading = "Rendering next frame"
```

When new content and its loading state belong together, publish both through
one `update()` call. This keeps the previous renderer mounted behind the opaque
overlay, then reveals the replacement without an intermediate frame:

```python
pane = server.panes.add_image(placeholder, loading="Rendering first frame")
frame = render(phase)
pane.update(frame, loading=False)
```

The same `loading=` creation and update arguments are available on image,
video, matplotlib, Plotly, and Viser panes. Passing `None` to `update(..., loading=)`
leaves the current loading state unchanged.

For controls that replace the meaning of a pane, bind those inputs once:

```python
selector = server.gui.add_dropdown("Dataset", options=("train", "validation"))
pane.invalidate_on(selector)
```

The browser hides the old content as soon as an edit is queued, before GUI
throttling or network delivery. It accepts content again only when the update
includes the receipt for its latest edit. The callback must synchronously clear
obsolete server content, and background work must reject obsolete results. The
receipt also settles same-value and rejected edits; reconnecting restores the
server's current snapshot. Bind only live shared controls from this server.

### Streaming

Every browser receives the image bytes the application encoded, set by `format`
and `jpeg_quality` (`85` by default). Leika waits for a browser to receive each
batch before sending it the next from the same queue, so queued updates coalesce
to the newest frame: a slow connection receives fewer current frames, and one
viewer's connection never slows another's.

Applications can check `pane.has_viewers` before expensive routine rendering:
it is true while the pane is visible and some connected browser shows its page.
Explicit selection and loading updates should still publish their new content.

Updates apply whether or not the pane's page is currently selected. Switching
back shows the handle's latest retained content without creating another pane.
An inactive update is still prepared and retained by the Python server, but it
is not serialized into or compressed as an outbound frame for browsers viewing
other pages, nor decoded or stored by them. Page selection does not pause
caller-side queries or rendering work; an application that wants demand-driven
computation must still decide when to produce an update.

Setting `visible=False` removes a pane from the active page's layout while
retaining its renderer. Showing it again preserves the Viser iframe and native
video playback position and manual pause state. `remove()` disposes the renderer.

Handles also carry `visible` and `remove()`. Matplotlib and Plotly handles
expose `figure` under the ownership rules above, and assigning to it is the
same as calling `update()`.

Removal is terminal. The stable `pane_id` remains readable, but other reads,
updates, and assignments raise `RuntimeError`; repeating `remove()` emits a
warning and is otherwise a harmless no-op.

## Layout

By default each new pane splits off to the right of the last visible one. The
row, column, and grid helpers divide space equally instead, with the same
`add_*` methods as `server.panes`. Their `relative_to` names the visible pane
the group's first pane splits off: to its right for a row or grid, below it for
a column. A row or column's `placement` picks that edge instead, so
`server.panes.add_row(relative_to="scene", placement="bottom")` builds a row of
equal panes beneath the `scene` pane.

```python
grid = server.panes.add_grid(columns=2)
grid.add_image(frame, pane_id="field", title="Field")
grid.add_plotly(figure, pane_id="signal", title="Signal")
```

These are creation-time hints within the owning page only. Each page has an
independent saved arrangement, and that arrangement wins on reload. Stable
`page_id` and `pane_id` values let the browser match a page and its panes after
a Python restart; changing a display name or pane title does not change that
identity.

Each pane is a card with a header row: an icon for its kind of content, its
title, and a zoom button. The header is the pane's handle. Drag it onto
another pane to rearrange them: the target's center swaps the two, and an edge
splits the target there. Or focus it and press Shift plus an arrow key to swap
with the nearest pane in that direction. Drag the gap between two panes to
resize them.

Pane boundaries snap to a 60-column by 60-row grid that fills the workspace.
Horizontal steps are 1/60 of its width and vertical steps are 1/60 of its
height, so equal full-axis splits into two through six panes align at any
aspect ratio. Focus a divider and use the arrow keys to move one step, or
Shift plus an arrow key to move four. Dense layouts expand the affected axis
in multiples of 60 when needed to keep every pane at least four columns wide
and three rows tall.

Two pane styles are offered in each browser's settings. Comfortable, the
default, draws separate rounded cards with an 8px strip of window chrome
between them and around the canvas, and 32px headers. Compact joins the panes
into one square-cornered surface that fills the canvas, divided by hairlines,
with 24px headers. Turning pane titles off hides the header row: a header then
overlays the top of its content, and appears while the pointer is over it or
it has keyboard focus.

### Zoom

Zoom fills the page's canvas with one pane. Click the zoom button in its
header, double-click the header, or press ⌘E (Ctrl+E on other systems) with
the pointer over the pane or, after keyboard navigation, its header focused.
Any of these, or Escape, restores the layout; an open menu, popup or dialog
takes Escape first. Keys typed inside an embedded Viser scene stay in its
frame, so click outside the scene, or use its header button, to restore. These
shortcuts and the palette's ⌘K and ⌘⇧P are reserved: `add_command` rejects
them as hotkeys. While a pane is zoomed the others stay mounted but
hidden, so Viser scenes and Plotly views keep their state; hidden videos
pause like offscreen ones and catch up when shown. Rearranging and resizing
wait until the zoom ends.

Zoom belongs to the browser and to one page: each page keeps its own while
the viewer switches pages, it is never saved, and removing or hiding the
zoomed pane ends it.

Page layouts are saved in the browser, keyed by server URL, `workspace_id`,
and `page_id`. A page without a saved layout starts from its placement hints.

## Native videos

Use `add_video` for one independent browser-native player. Python publishes its
source URL; the browser fetches and caches the media over HTTP. No video frames
are decoded or sent through the GUI connection by Python.

```python
from pathlib import Path
import leika

server = leika.Server()
pane = server.panes.add_video(Path("reach.mp4"), title="Reach")
pane.update(Path("grasp.mp4"), loading=False)
```

Compose a collection with the pane layout helpers:

```python
grid = server.panes.add_grid(columns=2)
for title, source in {"Reach": Path("reach.mp4"), "Grasp": Path("grasp.mp4")}.items():
    grid.add_video(source, title=title, autoplay=True, loop=True)
```

Each video is independently resizable and movable. A pane grid divides the
available workspace; it does not create a scrolling container. Titles use the
normal pane label, and the player fits its pane while preserving aspect ratio.

Sources may be local `Path` objects or absolute HTTP(S)/root-relative URL strings.
Local files use `register_http_asset`: immutable snapshots limited to 64 MiB per
file and 128 MiB across the server, with LRU retention. Serve larger collections
through an external media server. Browser codec support applies.

The compact playback bar uses Leika's theme and controls: play/pause, seeking,
elapsed/total time, playback speed, looping and fullscreen. It appears only while
the pointer is over the video pane; clicking or focusing a control does
not keep the bar visible after the pointer leaves. On touch devices it stays
visible. Fullscreen includes the video and its controls, including the speed
menu. Narrow panes show only elapsed time to keep the seek slider usable.
Set `fps=` to the media frame rate to enable previous/next frame buttons and
frame-sized seeking, for independent players as well as grouped videos.
Set `controls=False` to hide the bar. Controls operate locally in the browser,
independently for every pane, without Python callbacks.
Autoplay is muted to satisfy browser autoplay rules.
Offscreen players pause; manual pauses remain paused when returning to view.
An update with the same URL preserves playback; a different URL starts a new
player. Local assets support single byte-range requests for seeking; unsupported
multi-range requests receive the complete asset.

### Shared playback

A named group gives the videos on the displayed page one timeline in each
browser. The dock component and fullscreen overlays control that same timeline:

```python
server.gui.add_video_controls(sync_group="episode")
grid = server.panes.add_grid(columns=2)
for index in range(4):
    grid.add_video(
        Path(f"camera-{index}.mp4"),
        title=f"Camera {index}",
        sync_group="episode",
        fps=30,
    )
```

Without a label, the dock component is one full-width 32px row: play/pause,
previous/next frame, seek, elapsed time, speed and loop. Elapsed time stays
visible; hover over it for total duration. Pass a label, for example
`server.gui.add_video_controls("Playback", sync_group="episode")`, for a standard
24px labelled row containing only play/pause, seek, speed and loop. Both dock
layouts and video overlays use 12px gaps between icon bounds, text and the
timeline, with 24px button targets. The label
uses the same left column and styling as other GUI controls. Update
`controls.label` to switch layouts; `None` restores the full row.

The controller belongs to the viewer, independently of the dock's visibility.
Play/pause, seeking, speed and looping affect every group member; other browsers
keep their own playback state. The first declared member supplies initial
`autoplay` and `loop`. The longest clip sets the common duration, and shorter
clips hold their final frame until that timeline ends. Declare matching clips
with the same time origin; Leika does not infer timestamps or offsets.

Pass the same positive `fps` on every member to enable previous/next frame
buttons and frame-sized timeline steps. With unknown or differing rates, the
shared timeline still works but frame buttons are omitted. Stepping pauses the
group. A paused group with a known `fps` shows the frame at its time by seeking
each video to that frame's middle, `(k + 0.5) / fps`: a seek to a frame's exact
start can present the frame before it, so each step presents the next frame. This is time-based synchronization with drift correction, not a guarantee
of simultaneous frame presentation across browser decoders.

The group waits for visible members to load, seek or recover from buffering.
Hidden/minimized players pause individually and catch up when shown; hiding all
members or the browser tab freezes the common clock. A media error leaves the
group stopped with an error status. Replacing a source resets the common time to
zero while preserving the viewer's pause, speed and loop choices; updating the
same URL preserves position. Group names follow the pane-ID limits.

`pane.sync_group` and `pane.fps` are writable. Set `sync_group=None` on empty
placeholder panes so their duration does not affect the episode. Publish loading,
source and membership changes together with `server.atomic()`; the group waits
for loading members. In a group, a pane's hover bar fits just the fullscreen
button at the bottom right; fullscreen also exposes the shared playback controls.
With `sync_group=None`, the same controller drives the pane's independent hover
controls.

### Following a group's timeline in Python

Python can follow the frame each browser shows, for example to pose a 3D scene
beside the cameras. Register a timeline callback on the dock control:

```python
controls = server.gui.add_video_controls(sync_group="episode")

@controls.on_timeline
def follow(event: leika.VideoTimelineEvent) -> None:
    frame = round(event.time * 30)  # The presented frame of a 30 fps clip.
    print(event.client_id, frame, event.playing)
```

`event.time` is the media time of the frame the group's leading video (its
first visible video on the displayed page) actually presented, read with
`requestVideoFrameCallback`; `duration` (0 until metadata loads), `playing`
(the play/pause intent, still true while buffering), `rate` and `loop` describe
the group. While a callback is registered, each browser showing the group
reports, whether or not the dock control is visible:

- every frame the leading video presents, paused or playing, at most `fps` times
  a second when every member declares the same `fps`; the frame shown after a
  seek is always reported;
- every play, pause, rate, loop or duration change, with the time of the last
  presented frame;
- once when it starts reporting (on connect, or when the callback is registered)
  and whenever its page becomes visible again.

`event.changed` is true when the browser's timeline changed: its first report
after connecting or becoming visible, a play, pause, rate, loop or duration
change, and the frame presented after a seek (from the controls, a frame step or
a new source). It is false for frames presented by playback itself, and for a
frame the group re-seeks on its own to stay in step or to settle a paused frame.

A hidden page, or one showing none of the group's videos, reports nothing. Each
browser keeps its own timeline, so events from two playing browsers interleave;
`event.client_id` tells them apart. A scene shared by every browser should follow
the browser that changed its timeline most recently, rather than whichever
event arrived last:

```python
following: int | None = None

@controls.on_timeline
def follow(event: leika.VideoTimelineEvent) -> None:
    global following
    if event.changed:
        following = event.client_id
    if event.client_id == following:
        print(round(event.time * 30))  # Pose the shared scene for this frame.
```

Callbacks for one browser run in order, each before that browser's next message
is handled, so keep them short. An event is about 120 bytes; a 30 fps group
sends about 30 a second while playing and none while paused.
`remove_timeline_callback()` stops the reports once no callback remains.


### Custom playback

The same bar can control arbitrary Python content. Pass `duration` instead of
`sync_group`; Leika does not require a video, Viser, or a simulator:

```python
playback = server.gui.add_playback(duration=10, fps=30)

@playback.on_update
async def changed(event: leika.PlaybackEvent):
    # A stable snapshot of this browser command, even if another thread advances.
    print(event.action, event.state.time)
```

Python owns the clock. Assign `playback.time` when content advances, or call
`state = playback.advance(elapsed_seconds)` in an application loop and render
`state.time`. The helper respects `playing`, `speed`, `loop`, `buffering` and
`disabled`; it stops at the final time when looping is off. It starts no thread.
See [the runnable example](../examples/custom_playback.py). A simulator can
publish its actual progress instead of using the helper.

Times and duration are seconds. Supply `fps` for previous/next frame buttons and
frame-sized seeking. Seek clamps to the duration, and frame stepping pauses.
Play at the end starts again at zero. Looping controls the clock; an application
owns frame caching or any simulation reset needed to realize the requested time.

`on_update` runs after an accepted browser command (`play`, `pause`, `seek`,
`step`, `speed` or `loop`). Regular functions run in the callback pool and async
functions run in the event loop. `event.state` is immutable. `event.value` retains the requested seek time, step
direction (-1/+1), or speed; other actions carry `None`. This lets asynchronous
applications queue relative steps even while a reset or seek is pending. Programmatic
assignments, `update(...)`, and `advance(...)` do **not** invoke callbacks, so
publishing progress cannot create an input feedback loop. For queued simulator
work, consume these events on the simulator's owning thread.

Publish related changes together, for example
`playback.update(time=0, duration=5, playing=False)`. `duration=0` disables the
transport until content is available. `buffering=True` announces preparation
while leaving pause and seek usable; `disabled=True` prevents all interaction.
Hiding the bar does not stop application work. Python-controlled state follows
normal GUI scope: `server.gui` is shared across browsers; `client.gui` is private.
Reconnect restores the published state. Video groups keep independent
browser-local clocks; only a timeline callback sends their progress to Python.

Video duration, autoplay, looping and frame rate are configured on video
panes, not on their `add_video_controls(...)` dock control.
