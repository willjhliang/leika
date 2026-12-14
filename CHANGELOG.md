# Changelog

Notable user-facing changes are recorded here. This project follows semantic
versioning.

## Unreleased

Items marked breaking need call sites updated.

### New

- Video: `Panes.add_video()` adds a browser-native player for a file or URL
  (`VideoPaneHandle`). Python publishes only the source, and the browser
  fetches the media over HTTP. Videos that share a `sync_group` play on one
  timeline in each browser, driven by `GuiApi.add_video_controls()`
  (`GuiVideoControlsHandle`) in the panel, or by the bar of a member added
  with `controls=True` in its pane; with `fps`, frame steps and frame-sized
  seeks show every frame.
- Video: `GuiVideoControlsHandle.on_timeline(callback)` reports each browser's
  timeline for a video group to Python as `leika.VideoTimelineEvent`: the
  media time of the frame the group's leading video presented, duration,
  playing, rate and loop, on every presented frame (at most `fps` a second)
  and every play, pause, seek, rate, loop or duration change. `changed` marks
  the reports of a change, so a scene shared by several browsers can follow
  the one that changed its timeline most recently. Hidden pages do not report.
  Browsers report only while a callback is registered;
  `remove_timeline_callback()` removes callbacks.
- Playback: `GuiApi.add_playback()` adds play, pause, seek, speed and loop
  controls for a timeline that Python owns (`GuiPlaybackHandle`,
  `PlaybackEvent`, `PlaybackState`). Browser commands reach `on_update`, and
  Python publishes the clock by assigning `time` or calling `advance()`.
- Panes: `Panes.add_pane()` reserves an empty pane, and every `PaneHandle`
  switches its content with `set_image()`, `set_video()`, `set_matplotlib()`,
  `set_plotly()`, `set_viser()` and `clear()`. `invalidate_on(*controls)`
  hides a pane's stale content as soon as a bound input changes, and
  `has_viewers` lets producers skip routine work nobody sees. A hidden pane
  keeps its renderer, so a Viser scene or a video keeps its state.
- Workspace: zoom fills the page with one pane from its zoom button, a
  double-click on its title pill or ⌘E/Ctrl+E, and Escape restores the layout.
- Workspace: Reset panes, in the command palette, returns the selected page's
  panes to where Python placed them and restores a zoomed pane, in that
  browser alone. The palette, its header button and ⌘K/Ctrl+K are there
  whenever the page shows a pane, with or without commands of its own.
- Dropdowns: `GuiDropdownHandle.on_open()` runs a callback when a viewer opens
  the menu, so it can refresh `options`; `remove_open_callback()` removes it.
- Remote access: with `allowed_hosts=None`, `Server()` reads host names to
  allow from `~/.config/leika/allowed_hosts.json` (or
  `$XDG_CONFIG_HOME/leika/allowed_hosts.json`).
- Typing: the keyword arguments that the `add_*` methods share are typed once,
  as `leika.GuiOptions` (`order`, `visible`), `leika.GuiInputOptions` (also
  `disabled`, `hint`), `leika.GuiButtonOptions` (also a button's `label`,
  `color`, `icon`) and, for panes, `leika.PaneOptions` (`pane_id`, `title`,
  `visible`, `loading`), which wrappers can reuse to forward them. Calls are
  unchanged.

### Changed

- GUI (breaking): each page has its own control panel. A page's `gui`
  (`page.gui`) adds controls and commands that show, and whose hotkeys work,
  only while a viewer has that page selected, so switching pages switches both
  the panes and the controls. `server.gui` is the default page's
  (`server.pages.default.gui`): its controls and commands no longer show on
  other pages, so move those that belong to another page to that page's `gui`.
  `client.gui` adds to that client's view of the default page. Modals,
  notifications and `configure_theme` stay workspace-wide.
- GUI (breaking): overlapping controls are merged into one each.
  `add_list(..., mark="check" | "radio")` replaces `add_checklist()` and
  `add_radio_list()`, with `handle.marked`, the text of the marked rows, in
  place of `checked` and `selected`; `add_vector()` takes two or three
  components in place of `add_vector2()`/`add_vector3()`; `add_color()` takes
  an RGB or RGBA tuple in place of `add_rgb()`/`add_rgba()`, and a string
  color raises `ValueError` rather than `TypeError`;
  `add_folder(..., popup=True)` replaces `add_popup()`; `add_form(mini=True)`
  replaces `add_mini_form()`; and `add_toggle()` takes only a sequence of
  options, with `add_checkbox()` for a single true/false value. Their handles
  are `GuiListHandle`, `GuiVectorHandle`, `GuiColorHandle`, `GuiFolderHandle`
  and `GuiToggleGroupHandle`, replacing `GuiChecklistHandle`,
  `GuiRadioListHandle`, `GuiVector2Handle`, `GuiVector3Handle`,
  `GuiRgbHandle`, `GuiRgbaHandle`, `GuiPopupHandle` and `GuiToggleHandle`.
- GUI (breaking): tab groups are removed: `add_tab_group()`,
  `GuiTabGroupHandle`, `GuiTabHandle` and `leika.GuiTabGroup`. Group controls
  in folders, or put them on pages of their own.
- GUI (breaking): `merge=` is removed from `add_button()` and `add_toggle()`,
  with the rows' `merge` property: every button and toggle in a row is its
  own control, apart from its neighbors.
- GUI (breaking): containers are filled only with `with container:`; the
  direct `folder.add_*(...)` methods are removed. Also removed:
  `GuiApi.set_panel_label()` (set `server.pages.default.name`),
  `GuiModalHandle.closed`, `leika.DownloadContent` and `leika.PreviewContent`
  (use `FileContent`), `Server.add_notification()` and
  `ClientHandle.add_notification()` (use `.gui.add_notification()`), and
  `GuiFormHandle.actions`.
- GUI (breaking): `precision` is no longer an argument or property of
  `add_number()`, `add_vector()`, `add_slider()` and `add_multi_slider()`. A
  typed number commits exactly as typed, and only within `min` and `max`: out
  of range, the field stays marked invalid and leaving it restores the last
  value. It is sent once typing pauses for 500ms, on Enter or on leaving the
  field, never as a prefix of what is being typed; arrow keys step at once.
  Fields show up to 15 significant digits, or every digit of a whole number
  up to 2**53 - 1, and slider end labels up to 6; a number too long for its
  box drops digits after the point or switches to exponent notation (1.2e5)
  rather than being cut off, and a focused field shows it whole. An int
  value, min, max, step or `min_range` past ±(2**53 - 1), which a browser
  would round, raises `ValueError` (pass a float to round it in Python), and
  such a whole number from a browser is ignored. When Python refuses a
  browser's value, every browser shows the one it
  keeps. A control of ints refuses a fractional value, step, min or
  max with `ValueError` instead of truncating it.
- GUI (breaking): a removed handle keeps its last state for reading and
  refuses updates and callbacks. Each property change is validated once and
  published in one message before it commits, and assigning a misspelled
  property, or a private one such as `_source`, now raises instead of setting
  a plain attribute. Programmatic callbacks run in the order the changes were
  made, without a queue cap. Slider `marks` is a public property.
- Commands (breaking): `add_command` rejects Leika's own shortcuts as
  hotkeys, since one key press would have triggered both: Cmd/Ctrl+K and
  Cmd/Ctrl+Shift+P open the palette, and Cmd/Ctrl+E and Escape zoom panes.
  Page hotkeys also skip keys a popup or drag has already handled.
- Pages and notifications (breaking): a page name, a notification title or a
  popup folder's label that is empty or only whitespace raises `ValueError`.
- Panes (breaking): `Panes`, rows, columns and grids share one set of `add_*`
  methods, which no longer take `placement` or `relative_to`, and
  `leika.Placement` is removed. A new pane splits off the latest visible pane.
  To start beside a particular pane, pass `relative_to=` to `add_row()`,
  `add_column()` or `add_grid()`, which raise `ValueError` at creation for an
  unknown or hidden pane; `add_row()` and `add_column()` also take
  `placement=`, the edge of `relative_to` their first pane splits off
  (`"right"` and `"bottom"` by default), so a row of equal panes can sit
  beneath another pane.
- Panes (breaking): `server.stop()` leaves pane handles as they are instead of
  retiring them, and `PaneHandle` is no longer generic.
- Theme (breaking): replace `configure_theme(dark_mode=True/False)` with
  `configure_theme(theme="dark"/"light"/"auto")`, which sets the Settings
  **Theme** option a browser starts on. It applies on the browser's first
  visit and again whenever a call changes it, never on a reload or reconnect,
  so a viewer's own choice stays. The default `theme=None` leaves each
  viewer's setting as it is; **Auto** follows the OS.
- Control panel (breaking): the panel docks to the left edge as a full-height
  sidebar by default, a card like the floating panel's, inset by the panes'
  8px gap and raised as they are:
  `configure_theme(control_layout=...)` now defaults to `"left"`, and
  `"floating"` restores the floating window. The panel still floats, docks to
  the left or right edge, and resizes its width from a side edge, by dragging
  or with the arrow keys, in the steps a pane divider takes, a sixtieth of
  the canvas. A header click collapses it, and a press held still on the
  header for half a second returns it to where and how wide it first was.
  Docked, it collapses into its edge, as dragging its inner edge well past
  its narrowest also does. The pointer within 256px of either edge slides a
  16px sliver of the card into view there, and resting within 128px, off a
  control, slides the card in over the canvas, to where it would dock on
  that side, until the pointer leaves it; both bands work over a Viser scene
  Leika proxies as anywhere else. A popup, hint or dialog it opened,
  such as a form or a preview, or a press that began on it, such as
  selecting its text, pauses that until it ends, and keyboard focus or a
  text field in use keeps it out. A header click on it docks it there. Keyboard
  and touch get a round button centered on its edge instead, which docks
  it. Floating, it collapses to its header, which fades to Leika's mark a
  second after the pointer leaves unless one of its menus is open. The
  phone's bottom sheet shares the same collapsed state and, on a page
  without controls, shows only its header. Each browser
  remembers the arrangement per server and `workspace_id`, and
  `control_layout` places the panel until the viewer moves it. Saved panel
  layouts reset once.
- Transport (breaking): `leika.infra` is removed. The WebSocket and HTTP
  server is now private; use `leika.Server`. Custom message roots and
  low-level servers are no longer supported.
- Server (breaking): `remove_client_connect_callback()` and
  `remove_client_disconnect_callback()` are removed, and duplicate
  `allowed_hosts` names now collapse instead of raising.
- Workspace: panes are cards in the style of the Rex terminal app. A pane's
  title is a pill that drags the pane, or a round grip when it has no title,
  with a round zoom button beside it; the title is set like a control label
  and darkens on hover, as the button does. A drag carries the title or grip
  from where the pointer took it, over the control panel too, with a mouse
  or a finger. A lone video's playback bar is raised the same way at its
  foot. These, a list row's grip and remove, and a
  media preview's expand button show while the pointer is over their pane, row
  or preview, while keyboard focus is in it or one of its menus is open, and
  always on touch screens; the Pane titles setting keeps pane titles shown.
  Settings gain a Style choice: Comfortable cards, or Compact panes
  joined into one surface divided by hairlines, which also squares folder
  outlines and shrinks the header controls. The control panel has equal
  margins on every side, and its header leads with Leika's mark and, 4px
  past its round button, the page's name or menu. The mark shows the connection: it stands
  still while connected with the page ready, turns while it connects or a
  page replays, half a turn a beat, a swing then a rest (pulsing instead
  under reduced motion), and grays without a connection. A click turns it
  once and opens its details, which end with the server's address and,
  under it, Leika's version and links, both centered; settings no longer
  carry the version. The page menu and folder titles are pills in a label's
  weight, and icon buttons everywhere are circles, bare until a round tint
  on hover. Folders outline
  their contents like a pane, and open dropdown menus widen to fit their
  longest option. Pane boundaries snap to a grid that aligns equal
  splits of two to six panes, and only the resize cursor marks the gap
  between two panes.
- Panes (breaking): `ImageFit` is renamed `ContentFit`, and the Image fit
  setting is now Content fit, which video panes follow too; `add_video()`,
  `set_video()` and `VideoPaneHandle.fit` take a `fit` as images do.
- Previews (breaking): `add_preview_button()` and `send_file_preview()` show
  documents only: Markdown, plain text (`.txt`), PDF and, new, HTML (`.html`,
  `.htm`). A page runs in a sandboxed frame, where its scripts run but cannot
  reach the Leika page, and its links open in a new tab. Every other file,
  images, video, audio, CSV, JSON, YAML, logs and source code included, now
  shows the card offering its download; show media in a pane or with
  `add_image()`, or send it with `add_download_button()`.
- Command palette: it opens from a button in the panel header rather than
  from Settings, opens and closes without animation, its search ranks
  commands with cmdk's built-in matching, and no "Commands" heading sits over
  its list.
- Control panel: it opens in its configured placement, with the saved
  arrangement and theme, from the first frame rather than moving into place
  once the connection opens. A reconnect keeps its controls and page menu on
  screen, inert, until the server has sent them all again; the phone sheet
  stays open while a page's controls arrive. Its icon buttons, those in
  rows (a list entry's grip and remove, a color row's reset and picker, a
  mini form's send) and pane zoom name themselves in Leika's tooltip (zoom
  with its shortcut), header popouts
  grow from their trigger, and the connection popout names a refused
  connection's reason and formats byte sizes for the browser's language.
- Motion: popups, menus, hints and dialogs open and close by one 100ms
  transition on a strong ease-out curve, and folders by a height transition;
  either turns back from where it is when reversed mid-way. Panes keep up with
  the window and the control panel as they resize; keyboard rearranges,
  divider keys and keyboard zoom land at once, while pointer zoom and
  rearranges ease with each pane's content resized once. Under reduced motion
  popups, hints and notifications only fade, and folders open at once.
- Hints: a labeled control's hint opens at its label rather than over the
  control. Hovering the label opens it above the label, its arrow on the
  label's words, with the whole label first when the panel cuts it short;
  keyboard focus on the control opens the same tooltip, and hovering the
  control opens none. A control without a label, such as a button that names
  itself, keeps its hint over itself.
- Touch: pane and panel drags start after 10px (4px with a mouse), and the
  panel edge and pane dividers have 24px touch targets. A finger can drag
  list entries and the color area. A slider takes a finger only once it
  moves sideways, so a
  vertical swipe across one scrolls the phone sheet and a tap sets it on
  release; it takes mouse and pen clicks a little off its track. Text fields
  use 16px text on touch screens, so phones do not zoom in on them. A long
  press on a control's label or a hinted icon button shows its hint, and a
  label the panel cuts short in full, in Leika's tooltip for 1.5s after the
  finger lifts; the press selects and presses nothing.
- Phone sheet: it spans the window's width. A finger on its header carries
  it, with notifications on its top edge; let go, it settles open or folded
  by where it is and how fast it moved, stretches less and less past its
  ends, and can be caught while settling. A tap on the header still folds or
  unfolds it, and a fold restored on reload shows at once.
- Overlays: menus, popovers, dialogs (Python modals, the command palette and
  file previews) and notifications take the floating panel's rounded corners
  and shadow in both styles, and their rows and search fields round to
  match. Tooltips keep their look, and a full-window preview stays square.
- Controls: they take the shell's materials at their existing sizes. Fields
  are a quiet fill inside an edge that darkens on hover; buttons lift off the
  panel, and inverse ones keep the accent fill; each toggle sits in a well of
  its own, raised while on; read-only values sit in a muted well;
  checkboxes, radios, switches and slider thumbs take the fields' edge, so
  every control has one outline; and slider and switch thumbs are raised.
- Spacing: the control panel's spacing sits on a 4px grid. Folder outlines
  and popouts set their rows 8px in (from 10px), with a folder's title 8px
  into its pill to match; the header's controls are 8px apart (from 6px);
  and a control scrolled into view by the keyboard stays 8px from the
  scroller's edge.
- Focus ring: keyboard focus is one 2px ring on every control and the shell,
  filled buttons and the password page's Unlock included, at 3:1 or more in
  both themes, and neither scrolling nor tooltips cover it. Unselected
  segment labels reach 4.5:1, and dark invalid fields take the full error
  color.
- Corners: every rounded corner is a squircle in Chromium-based browsers, so
  pills are continuous capsules; circles stay round, and other browsers keep
  round corners.
- Loading: a page's control panel shows as soon as it arrives, before the
  panes, in its own font: at 4x CPU throttling its first control appears
  after 1.2 s instead of 3.2 s on a first visit and after 0.7-0.8 s instead
  of 2.5 s on a reload (at 1x, 0.3 s instead of 0.8 s). The client is a small
  page plus a script, stylesheet and fonts under content-hashed names in
  `assets/` beside it, which the browser's cache keeps (behind a password
  too), so a revisit downloads only the page: over an SSH tunnel, a reload
  behind a password draws a Plotly plot in about 0.5 s instead of 1.3 s. A
  reverse proxy in front of Leika must forward `assets/` too, and a path
  prefix needs its trailing slash. Geist's Cyrillic,
  Vietnamese and extended-Latin subsets load only when text needs them, and
  the Markdown preview's worker on the first streamed preview. Browsers that
  accept Brotli (localhost and HTTPS) get the script and stylesheet 17%
  smaller. A first visit downloads about 385 KB instead of 625 KB.
- Plotly: a browser loads Plotly's runtime from a cached URL when it first
  draws a plot, instead of receiving all 4.85 MB in every connection's
  replay, so a page with no plot on screen is ready several times sooner
  (the showcase at 4x CPU throttling: 4.8 s to 0.9 s).
- Streaming: PNG images (RGBA, or `format="png"`) encode about twice as fast,
  so a 640x480 RGBA stream keeps up with 30 Hz (from about 19 fps), and
  float images convert to 8-bit with about a third less Python time per
  frame. Plotly panes and plots decode their NumPy arrays once, so a resize,
  theme or margin change redraws a large figure several times faster, and
  large figures serialize up to twice as fast in Python.
- Latency: a message to an idle connection goes out at once, so browser edits
  are answered about 17 ms sooner, and opening, reconnecting to or switching
  pages no longer waits out the 1/60 s batching delay (a reconnect to a ready
  page: 19 ms to 2 ms on localhost). Busy streams are paced in 1/60 s slots,
  so a steady 60 Hz stream arrives without dropped updates (a 720p image
  stream: 54.9 to 59.6 fps). With the default `verbose=True`, the first
  browser's page appears about 150 ms sooner.
- Server cost: setting GUI values takes about 35-40% less Python time, and a
  10,000-option dropdown about 75% less. An idle browser no longer holds a
  copy of its last message batch in server memory (about 1.7 MB on a large
  page).
- Responsiveness: number fields and slider labels measure their text without
  laying out the page, so a panel resize on a page of many controls takes
  15-20% less main-thread time, and switching to such a page responds about
  20% sooner at 4x CPU throttling. Dragging dividers or panes and resizing the
  window re-render only the panes' boxes, not their titles and content.
  Marking or editing a list entry renders only its row, so a click on a
  300-entry list responds twice as fast (286 ms to 139 ms).
- Layout stability: GUI images, Plotly plots with `aspect`, a playback bar's
  time and its frame steps hold their space before their content arrives, and
  numbers in the panel, its popups and modals use tabular figures, so nothing
  below or beside them moves. A page switch no longer slides dividers into place.
- Accessibility: the workspace and the panel are landmarks, with the panel
  first in Tab order; each control's hint is its description; vector fields,
  color channels, the color area, playback controls, list marks, mini-form
  buttons and untitled panes ("Image 2") have names; divider values and pane
  announcements are in percent; Page Up, Page Down and Shift with an arrow
  move a slider ten steps; a list's Add focuses its new entry; and the
  password page announces why it refused.
- Previews: a preview's title truncates in one row with its controls, ending
  with Close, evenly spaced between the popup's top and the file or media,
  which sits in a pane on the window's background, drawn as the workspace's
  panes are in either style; every file opens at the window's height, so a
  PDF has as much room as writing;
  the table of contents shows only where the popup has room;
  links that leave a document open in a new tab; closing with the keyboard
  returns focus to its button; and a preview button opens the right viewer
  before its file arrives. Notices say what happened and what to do next.
- Dropdowns: one with more than 100 options opens searchable and draws its
  first 100 matches, so 10,000 options open in about 0.2s rather than 2s.
  Typing at a searchable dropdown opens its search with what was typed and
  highlights the first match, so Enter picks it.
- Video: a lone video's bar drops frame steps, speed, time and then loop as
  its pane narrows, its buttons and speed say what they do in Leika's
  tooltip, a video that cannot play says so in its pane, and speeds show at
  most three significant digits.
- Plotly: figures that set no margins get compact ones, so small plots are
  mostly plot. In a pane, the top margin also holds the pane's title row, the
  mode bar below it (however many rows a narrow pane wraps it to) and the
  figure's title, so none covers the plot. The mode bar leaves out Plotly's
  logo, and a Plotly pane lays out once a resize settles rather than every
  frame. A pane too short for a usable plot under its mode bar leaves the bar
  out, and a pane or GUI plot too small for any plot draws nothing until it
  has room, rather than failing.
- Notifications and modals: notifications swipe away down or left, keep line
  breaks and can be selected; one shown with `with_close_button=False` cannot
  be swiped or Escaped away. Dismissing a modal closes it at once and tells
  Python as it begins, a modal that Python closes plays the same exit, and a
  tall modal scrolls under a fixed title.
- Password page: it says why it refused (wrong password, too many attempts,
  server unreachable) without moving its card, shows "Unlocking…" while it
  checks, and paints whole in its own inlined fonts.
- Browser storage: display settings move to a new storage key, so each
  browser's saved theme, accent, content fit and pane-title choices reset once,
  as does the color picker's remembered output format. Pane layouts saved by
  Leika 0.3 (version 2) are no longer migrated, so such a default page starts
  once from its creation-time placement.
- Ports: when the requested port is taken, the server tries the next ones and
  reports the one it bound as `server.port`; `port=0` still lets the OS choose.
- Viser: Viser panes are proxied through Leika's own port and password,
  including the fonts and worker assets of Viser 0.2.11 and newer, so a tunnel
  or SSH forward needs only Leika's port. A password-protected server refuses
  a Viser server that is not bound to loopback, and clients cannot request a
  Viser share tunnel through the proxy. The proxy uses the new `httpcore`
  dependency, which Leika imports only once a Viser pane is added. A Viser
  pane is titled "Viser" by default.
- Dependencies: Leika supports simulator environments pinned to WebSockets 12
  and Pillow 11.3, and the `examples` extra accepts Viser 0.2.11 or newer.
  Rich is no longer a dependency, so connection log lines are plain text, and
  Pygments moved to the `docs` extra.
- Limits: Leika no longer limits what its own program sends; only browser
  input stays bounded and validated, including the 64 MiB upload limit.
  Removed in Python: GUI limits (4,096 components per scope, 1,024 commands,
  32 modals, 128 notifications, 64 levels of nesting, 4,096 items per
  collection, 16,384-character labels and entries, 1 Mi-character text and
  HTML, scope and server budgets, 256 callbacks per handle, a 256 MiB upload
  budget and 128 active uploads); page and pane limits (128 pages, 128 panes,
  16 Viser panes, shared payload, text and raster budgets, 16 Mi-character
  Matplotlib SVG); Plotly preflight (500,000 values, 4,096 config items,
  16 Mi-character JSON); image limits (16,384-pixel sides, 32 Mi pixels, a
  512 MiB server-wide preparation budget); download caps (256 MiB, 65,536
  parts, 128 active transfers per client); the 256-job pending callback cap;
  the 256-entry caps on connect and disconnect callbacks and on
  `allowed_hosts`; and outgoing message size limits and HTTP response
  budgets. Removed in the browser: length and entry-count limits on text
  inputs and lists (each browser message is bounded by the 4 MiB inbound
  limit); size, part and count limits and filename and MIME re-checks on
  downloads and uploads; header checks and a page-wide pixel limit on images;
  and count and size limits on panes, GUI controls, modals, commands and
  notifications, which now apply exactly as the server sends them, without
  dropping the connection. A cached page is no longer evicted early under
  memory pressure.
- GUI: a form's Reset and Submit are drawn by the browser rather than added as a
  row of buttons, so children may use any order. A file button stays busy while
  it sends without changing its `disabled` property, and the progress bar is
  display only. A mini form refuses a submit while it or its field is hidden,
  disabled or read-only. A notification shown again updates its toast in place.
- GUI: button and toggle rows accept new `options` of any count. A single
  `color` covers every option, and a per-option sequence must match. A
  toggle row given new options keeps those still on, and a required row
  left with none turns on its first. Changing a folder's
  `expand_by_default` opens or closes it in open browsers.
- GUI: a browser update other than a press no longer fires a button's
  `on_click`; disabling or hiding an upload button aborts an upload in flight;
  and a disabled or hidden preview button no longer reloads or watches its
  file.
- Plotly: GUI plots now follow the viewer's light or dark theme like Plotly
  panes, through one shared serializer. Plotly's browser runtime is sent once
  to every browser after the first figure, including browsers viewing pages
  without one; a reconnecting browser keeps the runtime it already loaded.
  Any `go.Figure` subclass is accepted, and Plotly and Matplotlib
  serialization no longer take a server-wide lock.
- Images: GUI and pane images go through one preparation path that always
  encodes with Pillow, even when OpenCV is installed, using fast PNG
  compression (level 1) as OpenCV did, and accepts `numpy.ndarray`
  subclasses. The browser decodes every image itself; one it cannot decode
  shows its ordinary broken-image state instead of a Leika status and download
  button.
- Markdown: local images resolve with ordinary filesystem semantics from the
  document's directory or `image_root`, so that directory no longer confines
  which local images a document can show. Previews reuse recent completed
  documents when reopened, while checking the source and linked images for
  changes: unchanged documents skip another transfer, text decode and parse,
  and manual Reload still reads a fresh copy. Figures appear in document order
  as each image becomes ready, without waiting for later images, and reopened
  previews mount the first blocks before the rest of the cached document.
- File sends: inside an atomic block or on the event loop, each client's
  transfer from `Server.send_file_download()` and `send_file_preview()` runs
  on the shared callback pool. Files, runtime HTTP assets, previews and
  Markdown images are read with plain `open()`, so a FIFO or device path
  blocks as it would anywhere else, and `Path` subclasses are passed through
  as given. A file link toast stays usable across a reconnect until it is
  closed.
- Server: synchronous callbacks and deferred file transfers share one plain
  32-thread pool. `stop()` called from a synchronous callback now waits for
  the server thread directly instead of handing the wait to a finalizer
  thread.
- Delivery: each browser acknowledges a batch before it is sent the next from
  the same queue, so queued updates coalesce on slow connections instead of
  building up. Server-to-browser messages are encoded once when queued and
  shared by every client. The client keeps its WebSocket on the page instead
  of a worker and applies what has arrived once per animation frame, instead
  of replaying the server's timing or closing the connection over its own
  queue and send limits.
- HTTP: a page built from different code than the server is turned away with
  one "Protocol mismatch" reason that covers both the schema and the package
  version. The client page is served only at `/` and `/index.html`.
  `Server.register_http_asset()` names every asset
  `/leika-assets/<hash><suffix>`, without an image's size. The client's
  content-hashed files and Plotly's runtime are `public, immutable`. Behind a
  password, only the browser keeps them (`private, immutable`), every response
  that carries the app's data, from the page to registered assets, is
  `no-store`, and `CDN-Cache-Control: no-store` keeps every response out of
  CDNs.
- Build: the `leika-build-client` console script and the `LEIKA_CLIENT_BUILD`
  environment variable are removed. A source checkout still rebuilds the
  browser client when its sources change, judged first by their sizes and
  modification times, so a server starts without reading them all, and
  `make build-client` builds it explicitly. Building needs `npm` on `PATH`;
  Leika no longer downloads Node.
  The sdist now carries the built client instead of its TypeScript sources,
  and no longer includes the documentation; change the client from a git
  checkout.
- Examples: the showcase replays a recorded episode of Isaac Lab's in-hand
  cube reorientation task: a Viser scene poses the Allegro hand's link meshes
  and the textured cube from Isaac Sim's assets by their recorded poses,
  follows three synced 896 px camera clips, and has controls that show the
  cubes' axes and restyle the hand. It needs Viser 1.1. The README shows it
  in light and dark. `all_features.py` uses every pane type, control and
  feature across four pages, with a Stress page of worst-case
  data: long, unbroken, right-to-left and emoji text, extreme numbers, 10,000
  options, hundreds of list rows, many panes, a 60 Hz control, a burst of
  notifications, a slow callback and a long modal.
- Docs: the site takes the app's colors, and the component gallery shows each
  component at the app's own size, cut out on the control panel's color, with
  a wider card for popups, dialogs, toasts and the command palette.

### Fixed

- Path prefixes: behind a proxy that serves Leika under a path, such as
  JupyterHub's `/user/<name>/proxy/8080/`, or with `?websocket=`, Markdown
  images and links to registered assets, file previews' figures, video panes
  and Viser panes load from the server's root. HTML from `add_html` uses an
  asset URL as written.
- Commands: a `hotkey="space"` command fires on the space bar; it never
  matched before. Space and Enter without modifiers now go to a focused
  button, link, checkbox, switch, tab, option or menu item rather than to a
  page hotkey. Hotkeys and pane zoom keys work after using a slider, checkbox,
  radio, button or color control; only fields that take typed text hold them
  back.
- Focus: closing the command palette, a header popout or a dialog from the
  keyboard hands focus back without opening that button's tooltip, and a
  dialog returns focus to what had it when it opened, so after the palette
  opens from the canvas the next Escape restores a zoomed pane.
- Server: `stop()` returns within about a second when a viewer's connection
  has gone silent (a dropped tunnel, a sleeping laptop), rather than raising
  after 10 seconds.
- Reconnecting: a page comes back by itself after its laptop sleeps or its
  tunnel drops, rather than showing a dead connection as connected until
  reloaded. The server sends each browser a keepalive every 10 seconds, and a
  page that hears nothing for 30 seconds reconnects, at once on waking from a
  longer sleep.
- Dropdowns and popovers close on a click over an embedded scene.
- Markdown: an image inside the label of an unfinished image, as in
  `![a ![b](c.png)](`, now shows its local file.
- Password page: it follows the light or dark theme a viewer chose in
  Settings, in the app's current colors; it read an older storage key, so it
  followed only the OS.
- Buttons: `on_hold` fires while Space or Enter is held on a focused button,
  and a held Enter presses a button once. A hold button clicks only when
  released inside it, and two quick presses of a button group's buttons reach
  Python as two. An upload shows its progress bar only once it takes 200ms,
  its failures end with "Try again.", and disabling its button mid-upload
  says the upload stopped.
- Text: dialog and notification titles with long paths wrap inside them with
  space between their lines, a text field wider than its value ends in an
  ellipsis, right-to-left labels scroll from their start, right-to-left
  text fields, list entries, notifications and Markdown lay out from the
  right, and Python's HTML stays within the panel.
- The mouse wheel over a focused number field scrolls the panel instead of
  changing the number.
- Colors: a color row's Reset restores the declared value after a hide and
  show or a reload, and a disabled color picker ignores arrow keys. Settings'
  accent Default swatch shows the theme's real accent in either scheme.
- Command palette: it shows each command's description.
- Edits: a control edited over a slow link ends on the value Python keeps.
  Python answers each browser edit with the value it accepted, and a browser
  keeps showing its own edit until that answer arrives, so a Python write
  during an edit, a callback that rewrites the value (upper-casing text,
  snapping a slider) or two viewers editing one control no longer leave
  browsers disagreeing with Python or garble typing.
- Notifications: one the viewer closed, or that timed out, stays closed in
  that tab through reconnects and reloads.
- Modals: while a reconnect holds the previous GUI, its modals are inert like
  the panel, and a modal Python still has open shows open once the new
  connection's GUI arrives.
- Rows: a mini form's field starts where its neighbors' fields start, and its
  send button ends where their fields end. A row's label column is sized from
  the folder, popout or dialog it is in rather than from the row, so every
  row there shares one label column and one field column.
- Previews: a watched file caught empty or partly written while it is
  rewritten in place no longer loses the reader's place; the preview returns
  to it once the file is long enough again.
- Theme: switching between light and dark while a dialog or popup closes no
  longer leaves its invisible backdrop over the page, blocking every click;
  the page still restyles at once.
- Download and preview buttons keep keyboard focus while they make their
  file, so a key press, or a preview closed with Escape, carries on from the
  button rather than from the top of the page.

## 0.4.0 — 2026-08-19

59 commits since v0.3.0. Items marked breaking need call sites updated.

### New

- Pages: `server.pages`, `Page`, and `Pages` add named canvases with independent
  layouts. Every server starts with a default page named by `Server(label=...)`;
  `server.panes` remains an exact alias for `server.pages.default.panes`.
- Radio lists: `GuiApi.add_radio_list()` and `GuiRadioListHandle` add editable or
  frozen, optionally labeled choices with at most one selection.
- Popups: `GuiApi.add_popup()` and `GuiPopupHandle` add a folder-like container
  whose controls stay behind one compact row until a viewer opens it.
- Pane loading: image, Matplotlib, Plotly, and Viser panes accept `loading=True`
  or status text, and `update(..., loading=False)` can reveal new content
  atomically.

### Improvements

- Client: the workspace, dock, controls, dialogs, panes, and previews now share
  one compact visual language and consistent focus and drag behavior.
- Docking: tabs reorder by their grips and can be torn into floating windows,
  redocked, or stacked. Double-click a torn-out tab's title to return it to its
  original group.
- Previews: dialogs open as soon as transfer metadata arrives, can fill the
  window, size media naturally, and remember whether each source uses full-window
  mode and shows a contents rail.
- Markdown: previews use GitHub-like typesetting, offer a contents rail that
  follows the current section, defer distant sections and media in long
  documents, and expand figures on demand.
- Controls: clipped labels, titles, choices, and unfocused fields reveal hidden
  text at a steady 40 pixels per second on hover. Editable fields yield to
  focus, and reduced-motion viewers jump directly to the end.
- Pages: each browser stores its selected page and per-page layouts locally,
  scoped by the server URL and stable `workspace_id`, `page_id`, and `pane_id`
  values. The default page imports a saved single-page layout from v0.3 when no
  current layout exists.
- Pages: pane payloads for inactive pages stay on the server, the browser keeps at
  most one completed page warm, and the persistent connection badge reads
  `Loading` while the selected page replays, even with the panel collapsed.
- API: `GuiPopupHandle`, `GuiRadioListHandle`, `NotificationHandle`, `Page`,
  `PageId`, `Pages`, and `PaneLoading` are available from the top-level `leika`
  package.
- Workspace chrome (breaking): the opt-in titlebar and `leika.theme`, including
  `TitlebarButton`, `TitlebarButtonConfig`, and `TitlebarButtonImage`, are gone.
  Compose a replacement header in the GUI; replace `control_layout="collapsible"`
  or `"fixed"` with `"left"` or `"right"`. `GuiApi.set_panel_label()` is now a
  compatibility alias that renames the default page, locally for `client.gui`.
- Remote access (breaking): Host and Origin validation protects against DNS
  rebinding. A wildcard bind trusts localhost spellings and IP-literal Host
  values only; list DNS, mDNS, and Tailscale names with
  `Server(allowed_hosts=[...])`. Forwarded headers are trusted only from the
  generated Cloudflare tunnel origin, and responses add `nosniff` and
  no-referrer policies.
- Embedding (breaking): `Server(allow_embedding=False)` is now the default and
  sends `Content-Security-Policy: frame-ancestors 'none'`. Notebook `show()` and
  other framed workspaces must opt in with `allow_embedding=True`.
- Python (breaking): Python 3.10 is now the minimum. The dependency minimums on
  supported Python versions exclude vulnerable Pillow and Pygments releases that
  older Python versions can no longer replace.
- Validation (breaking): public Python APIs stop silently coercing primitive
  values; booleans, strings, numbers, enums, and relevant NumPy arrays must have
  the documented types. Workspace, page, and pane IDs must be nonempty valid
  Unicode, at most 1,024 UTF-16 code units, and not `__proto__`, `prototype`, or
  `constructor`. A mini form requires exactly one direct editable field.
- Ports (breaking): a requested port is bound exactly instead of probing up to
  1,000 higher ports. Pass `port=0` for race-free automatic allocation and read
  the selected port from the running server.
- Resource limits (breaking): Leika-owned GUI, page, pane, raster, and protocol
  state is bounded at every scope instead of growing without limit. Headline caps
  are 128 active WebSocket clients per server, 4,096 live components per GUI,
  128 named pages and 128 panes per workspace, 16 Viser panes, and an effective
  128 MiB ndarray source per image-preparation call. The Architecture guide
  carries the complete table.
- Callbacks (breaking): callback lists and the programmatic callback queue are
  bounded. Button holds accept up to 64 requested rates, capped at 60 Hz; hold
  and client-connect/disconnect callbacks can now be removed explicitly.
- Notifications (breaking): auto-close now retires the server handle when the
  toast expires, and a successful update restarts its timer. Set `loading=True`
  or `auto_close_seconds=None` or `0` to suppress expiry.
- File providers (breaking): providers passed to `add_download_button()` and
  `add_preview_button()` must be synchronous. Complete asynchronous work before
  the press and return `bytes` or a `Path`; an awaitable result is rejected.
- Transfers (breaking): uploads are capped at 64 MiB per file, paced with
  acknowledgements, and cancellable. Downloads use an 8 MiB queued budget per
  client; browser assemblies are capped at 256 MiB, 65,536 parts, and 128 active
  assemblies. `chunk_size` is at most 8 MiB, filenames are validated, path
  sources must be regular files, and HTTP bodies have explicit server budgets.
  Sends made on the server event loop or inside `atomic()` are deferred and
  report path or transfer failures asynchronously.
- Rendering limits (breaking): Python rejects Plotly JSON and Matplotlib SVG above
  16 Mi UTF-16 code units, GUI HTML above 1 Mi UTF-16 code units, and oversized
  GUI or pane rasters before publication. Text, prose, and source previews render
  through 16 MiB and Markdown through 1 MiB. Refused file-preview and Markdown
  images remain downloadable, while Markdown no longer fetches external image
  URLs.
- Handles (breaking): removed GUI, pane, command, modal, and notification handles
  are terminal. Stable IDs remain readable; other synchronized operations raise,
  descendants retire recursively, and a repeated removal warns and does nothing.
- Batches (breaking): messages queued inside `server.atomic()` wait until the
  outermost context exits and keep their order, but may split into browser-safe
  windows. This is not a transaction or a delivery or rendering acknowledgment;
  `flush()` only bypasses the batching delay.
- Snapshots (breaking): successful ndarray and Plotly assignments store detached,
  bounded snapshots. Do not mutate those inputs concurrently during the call;
  Plotly getters return independent figures. Matplotlib sources are now weakly
  held, so retain the figure while using its pane handle.

### Fixes

- Connections: worker-local connection safety rejections now close cleanly; the
  client retries and keeps their diagnostic in connection details until it
  reconnects. Malformed browser messages are confined to the offending
  connection, while routine network closes remain silent.
- Pages: rapid switching no longer displays a stale page generation; reconnecting
  or refreshing restores the selected page and its layout.
- Images: live viewport, GUI, preview, and Matplotlib updates keep the previous
  frame visible until its replacement is decoded and admitted, eliminating blank
  flashes.
- Previews: an open preview follows its source file without reopening, scrolling
  no longer reloads it, and long Markdown documents keep headings and figures
  stable as deferred content settles.
- Lifecycle: disconnects release mounted GUI and pane resources before their
  shared browser budgets. Discarded preview jobs return their busy reservations,
  removed roots unlink from their registries, and shutdown retires cached assets
  and wakes blocked registrations.
- Panel: the collapsed page selector remains visible after selection, and the
  header keeps a stable row height while its status and controls change.
- Collections: frozen checklist and radio-list updates can change only check or
  selection state, not fixed labels, item counts, or ordering. In editable radio
  lists, arrow keys stay with the text caret; on a focused radio they navigate
  and select choices normally.
- Pane loading: opaque overlays stay above renderer controls and make underlying
  content inert.

### Misc

- Examples: the showcase keeps its simulation and Viser motion at 30 Hz while
  publishing coherent image and Plotly batches to Leika at 15 Hz.
- Docs: guides now cover pages, pane loading, and bounded state. The component
  gallery adds popups and radio lists and captures every component at 3× density.
- Notices: the production browser bundle carries complete generated third-party
  notices, and package validation requires them.
- Releases: one hash-constrained builder uses the tracked universal Python lock,
  builds twice for byte-for-byte reproducibility, and validates metadata,
  contents, provenance, and installation. Its validation-only Hatch hook never
  invokes Node, npm, or the network.
