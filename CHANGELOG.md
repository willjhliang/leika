# Changelog

Notable user-facing changes are recorded here. This project follows semantic
versioning.

## Unreleased

- Playback (breaking): `add_playback(sync_group=...)` replaces
  `add_video_controls()`, so one method, `GuiPlaybackHandle` and
  `PlaybackEvent` serve both a video group's bar and Python's clock. Pass
  exactly one of `sync_group` and `duration`. A group's timeline reaches
  `on_update()` and `remove_update_callback()` in place of `on_timeline()`
  and `remove_timeline_callback()`, and a group's bar can be `disabled`.
  `PlaybackEvent` carries the timeline's `time`, `duration`, `playing`,
  `speed`, `loop` and `changed` directly; its `action`, `value` and `state`
  are removed, and the group event's `rate` is now `speed`. `advance()`
  returns the new time. Removed: `GuiVideoControlsHandle`,
  `VideoTimelineEvent`, `PlaybackState` and `GuiPlaybackHandle.state`.
- Attributes (breaking): assigning an attribute that a Leika object doesn't
  have raises `AttributeError` on every object. A misspelled pane setting,
  such as `pane.titel = "Camera"`, used to be accepted and ignored, and a
  misspelled control property raised `TypeError`; `update()` with an unknown
  keyword still does. A server's settings, `pages`, `panes` and `gui`, a
  page's `panes` and `gui`, `Pages.default` and a client's `gui` and
  `client_id` are read-only. A subclass or mock that sets a new public
  attribute on an instance raises too: give it a leading underscore, or patch
  the class.
- Server: `sleep_forever()` returns on Ctrl+C instead of raising
  `KeyboardInterrupt`, so a script that ends with it stops without a
  traceback.
- Panel: the first control's focus ring, and the thumb of a slider at the
  top of the panel, are no longer cut off by the panel's header.
- Video groups: a group starting on a busy page plays, instead of seeking its
  videos back to its stopped clock over and over.
- Video groups: a looping group keeps playing when a video ends just before
  the loop wraps.
- Startup: the browser opens its connection before its first render, so a
  page over a remote link is ready about one round trip sooner, and
  `import leika` no longer loads Pillow until a JPEG is first encoded.
- Pages: every page loads once, when the browser connects, and switching pages
  is instant and loads nothing: Viser scenes keep their connection and camera,
  videos their position and plots their state. Hidden pages render nothing,
  including, in Chromium, a Viser scene that Python keeps changing, which
  applies the changes as they arrive, so its memory stays flat; their
  playing videos pause until shown, and the server holds back their replaced
  content until they show, as it does for every page while the tab is hidden.
  A reconnect keeps unchanged panes as they are.
- GUI: collapsing a folder, closing a popup or form, or hiding a control keeps
  its contents mounted, so reopening it rebuilds nothing and keeps its plots
  and typed text. Crossing the phone width moves the panel's controls between
  the panel and the sheet instead of rebuilding them. A reconnect keeps GUI
  images whose bytes are unchanged without decoding them again.
- Reconnecting: a reconnect, as after a phone backgrounds a tab or a laptop
  sleeps, keeps the open file preview and the notifications on screen instead
  of closing them, and a preview still waiting for its file gets it from the
  new connection. A page reload, as when a phone discards a backgrounded tab,
  reopens the preview the tab showed, at the reader's place, and keeps the
  tab's zoomed panes and the folders its viewer opened or closed.
- Panes: a pane bound with `invalidate_on` keeps its content mounted under
  the loading overlay, so a refresh no longer reloads a Viser scene or restarts
  a video, and settling the refresh sends only the edit's receipt instead of
  the pane's content again.
- Panes: dragging a pane or divider, and resizing the window or the docked
  panel, render only the panes whose place changes, on the page shown; a
  hidden page takes the new size when it next shows.
- Images: PNG encoding deflates in parallel strips on up to eight threads,
  about six times faster for a 1080p frame (127 ms to 22 ms), with the same
  file size.
- Plotly: the light and dark templates arrive once per connection instead of
  with every plot.
- Connections: a browser receives a large workspace without a network round
  trip per batch, so over a 40 ms link a workspace of 2,000 controls and 200
  panes loads in 0.1 s instead of 0.9 s.
- Viser: browsers revalidate a scene's client instead of fetching it again on
  an open server, and changing the theme no longer reloads a scene, which keeps
  the theme it loaded in. Neither a hung or stopped Viser server nor a spare
  connection a browser opened and never used makes stopping Leika wait or
  time out.

## 0.5.0 — 2026-12-14

149 commits since v0.4.0. Items marked breaking need call sites updated.

### New

- Video: `Panes.add_video()` adds a browser-native player for a file or URL.
  Videos that share a `sync_group` play on one timeline, driven by
  `GuiApi.add_video_controls()` in the panel or by a bar in the pane of a
  member with `controls=True`, which changes live; with `fps`, frame steps
  show every frame, and `on_timeline()` reports each browser's timeline to
  Python as `VideoTimelineEvent`.
- Playback: `GuiApi.add_playback()` adds play, pause, seek, speed and loop
  controls for a timeline that Python owns (`GuiPlaybackHandle`,
  `PlaybackEvent`, `PlaybackState`).
- Panes: `Panes.add_pane()` reserves an empty pane, and every `PaneHandle`
  switches its content with `set_image()`, `set_video()`, `set_matplotlib()`,
  `set_plotly()`, `set_viser()` and `clear()`. `invalidate_on(*controls)`
  hides stale content as soon as a bound input changes, and `has_viewers`
  lets producers skip work nobody sees.
- Workspace: zoom fills the page with one pane (its zoom button, a
  double-click on its title or ⌘E/Ctrl+E; Escape restores the layout), and
  Reset panes, in the command palette, returns a page's panes to where Python
  placed them.
- Previews: `add_preview_button()` and `send_file_preview()` show HTML files in
  a sandboxed frame.
- Dropdowns: `GuiDropdownHandle.on_open()` runs a callback when a viewer opens
  the menu, so it can refresh `options`.
- Remote access: with `allowed_hosts=None`, `Server()` reads host names to
  allow from `~/.config/leika/allowed_hosts.json`.
- Typing: `GuiOptions`, `GuiInputOptions`, `GuiButtonOptions` and
  `PaneOptions` type the keyword arguments that the `add_*` methods share, so
  wrappers can forward them.

### Improvements

- Client: polished visual styling. The header's mark shows the connection,
  and its popout shows the server's address and Leika's version.
- Control panel (breaking): it docks to the left edge as a full-height sidebar
  by default; `configure_theme(control_layout="floating")` restores the
  floating window. Docked, it collapses into its edge and slides into view as
  the pointer nears that edge; floating, it collapses to its header. Holding
  the header for half a second resets it. Saved panel layouts reset once.
- Pages (breaking): each page has its own control panel. `page.gui` adds
  controls and commands that show only while that page is selected, and
  `server.gui` is the default page's, so move controls that belong to another
  page to that page's `gui`. Modals, notifications and `configure_theme` stay
  workspace-wide.
- Controls (breaking): overlapping controls are merged.
  `add_list(mark="check" | "radio")` replaces `add_checklist()` and
  `add_radio_list()`, `add_vector()` replaces `add_vector2()` and
  `add_vector3()`, `add_color()` replaces `add_rgb()` and `add_rgba()`,
  `add_folder(popup=True)` replaces `add_popup()`, `add_form(mini=True)`
  replaces `add_mini_form()`, and `add_toggle()` takes a sequence of options,
  with `add_checkbox()` for one value. Their handles are renamed to match.
- GUI (breaking): tab groups and the `merge=` argument of `add_button()` and
  `add_toggle()` are removed, and containers are filled only with
  `with container:`. Also removed: `set_panel_label()`,
  `GuiModalHandle.closed`, `DownloadContent` and `PreviewContent` (use
  `FileContent`), `Server.add_notification()` and
  `ClientHandle.add_notification()` (use `.gui.add_notification()`), and
  `GuiFormHandle.actions`.
- Numbers (breaking): `precision` is removed from `add_number()`,
  `add_vector()`, `add_slider()` and `add_multi_slider()`. A typed number
  commits exactly as typed, within `min` and `max`, once typing pauses. Ints
  past ±(2**53 - 1), and fractional values, steps or bounds for a control of
  ints, raise `ValueError`.
- Handles (breaking): a removed handle keeps its last state for reading and
  refuses updates, and assigning a misspelled or private property raises.
- Validation (breaking): `add_command()` rejects Leika's own shortcuts
  (Cmd/Ctrl+K, Cmd/Ctrl+Shift+P, Cmd/Ctrl+E and Escape) as hotkeys, and a page
  name, notification title or popup folder label that is empty or only
  whitespace raises `ValueError`.
- Panes (breaking): `Panes`, rows, columns and grids share one set of `add_*`
  methods without `placement` or `relative_to`, and `leika.Placement` is
  removed; pass `relative_to=` to `add_row()`, `add_column()` or `add_grid()`,
  and `placement=` to the first two, instead. `ImageFit` is renamed
  `ContentFit`, which video panes take too. `server.stop()` no longer retires
  pane handles, and `PaneHandle` is no longer generic.
- Theme (breaking): `configure_theme(theme="dark" | "light" | "auto")`
  replaces `dark_mode=`. It applies on a browser's first visit and whenever a
  call changes it, so a viewer's own choice survives reloads.
- Previews (breaking): file previews show documents only: Markdown, plain
  text, PDF and HTML. Other files show a card offering their download; show
  media in a pane or with `add_image()`.
- Transport (breaking): `leika.infra` is removed; use `leika.Server`.
  `remove_client_connect_callback()` and
  `remove_client_disconnect_callback()` are removed.
- Build (breaking): the `leika-build-client` script and `LEIKA_CLIENT_BUILD`
  are removed. A source checkout rebuilds the client when its sources change,
  `make build-client` builds it explicitly, and building needs `npm` on
  `PATH`. The sdist carries the built client instead of its sources, and
  no longer the examples; tests that read either skip without them.
- GUI: button and toggle rows accept new `options` of any count, changing a
  folder's `expand_by_default` opens or closes it in open browsers, and a
  form's Reset and Submit are drawn by the browser, so its children may come
  in any order.
- Limits: Leika no longer limits what its own program sends. The GUI, page,
  pane, image, Plotly, download and callback caps are removed; only browser
  input stays bounded and validated, including the 64 MiB upload limit.
- Loading: a page's control panel shows as soon as it arrives, before the
  panes. The client's script, stylesheet and fonts are cached under
  content-hashed names in `assets/`, which a reverse proxy must forward, and
  Plotly's runtime loads from a cached URL once a plot is drawn. A first visit
  downloads about 385 KB instead of 625 KB.
- Streaming: PNG images encode about three times as fast, a message to an idle
  connection goes out at once, and busy streams are paced in 1/60 s slots (a
  720p image stream: 54.9 to 59.6 fps). Each browser acknowledges a batch
  before the next, so updates coalesce on slow connections, and each message
  is encoded once for every client.
- Responsiveness: setting a control's value takes about 75-85% less Python
  time, and a long dropdown's or list's about 98% less; resizing, switching
  pages and editing lists on large pages respond sooner; and a dropdown with
  more than 100 options opens searchable, so 10,000 options open in about
  0.2 s.
- Motion and touch: popups, menus, hints and dialogs open and close by one
  100ms transition that reverses mid-way, and only fade under reduced motion.
  Touch screens get drag thresholds, 24px targets, finger drags for list
  entries and the color area, a phone sheet that follows the finger, and hints
  on a long press.
- Accessibility: the workspace and panel are landmarks, every control and
  untitled pane has a name, a hint is its control's description, sliders take
  Page Up and Page Down, and a labeled control's hint opens at its label.
- Layout stability: images, plots with `aspect` and playback bars hold their
  space before their content arrives, and numbers use tabular figures.
- Plotly: GUI plots follow the viewer's theme like Plotly panes, and figures
  that set no margins get compact ones that also hold the pane's title row and
  mode bar.
- Markdown: local images resolve from the document's directory or
  `image_root`, reopened previews reuse unchanged documents, and figures appear
  in order as each becomes ready.
- Video: a lone video's bar drops controls as its pane narrows, and a video
  that cannot play says so in its pane.
- Ports: when the requested port is taken, the server tries the next ones and
  reports the one it bound as `server.port`; `port=0` still lets the OS
  choose.
- Viser: Viser panes are proxied through Leika's own port and password, so a
  tunnel needs only Leika's port.
- Browser storage: display settings move to a new key, so each browser's
  saved theme, accent, content fit and pane-title choices reset once, and
  layouts saved by Leika 0.3 are no longer migrated.

### Fixes

- Path prefixes: behind a proxy that serves Leika under a path, such as
  JupyterHub's, Markdown images, registered assets, preview figures, video
  panes and Viser panes load from the server's root.
- Windows: Plotly's runtime is served as JavaScript whatever type the registry
  gives `.js` files.
- Reconnecting: a page reconnects by itself after its laptop sleeps or its
  tunnel drops, and `stop()` returns within about a second when a viewer's
  connection has gone silent.
- Edits: a control edited over a slow link, by a callback that rewrites the
  value, or by two viewers at once ends on the value Python keeps.
- Keyboard: `hotkey="space"` fires on the space bar, Space and Enter go to a
  focused button or similar control first, hotkeys work after using a slider
  or button, and closing a popup or dialog from the keyboard returns focus
  without opening a tooltip.
- Buttons: `on_hold` fires while Space or Enter is held, a hold button clicks
  only when released inside it, and two quick presses reach Python as two.
- Overlays: dropdowns and popovers close on a click over an embedded scene,
  and switching theme while a popup closes no longer leaves an invisible
  backdrop over the page.
- Modals and notifications: a closed or timed-out notification stays closed
  through reconnects and reloads, and modals stay consistent across a
  reconnect.
- Text: long titles wrap, right-to-left text lays out from the right, and
  Python's HTML stays within the panel.
- Rows: every row in a folder, popout or dialog shares one label column and
  one field column, mini forms included.
- Previews: a watched file rewritten in place keeps the reader's place.
- Colors: a color row's Reset restores the declared value after a hide or a
  reload, and a disabled color picker ignores arrow keys.
- Password page: it follows the theme a viewer chose in Settings.
- Command palette: it shows each command's description.

### Misc

- Examples: the showcase replays a recorded episode of Isaac Lab's in-hand cube
  reorientation task, posing the Allegro hand and cube in a Viser scene beside
  three synced camera clips; it needs Viser 1.1.
- Docs: the site takes the app's colors, the README shows the showcase in light
  and dark, and the component gallery shows each component at the app's size.
- Dependencies: Leika supports Pillow 13 (Python 3.11 and newer), which fixes
  security advisories against Pillow 12, and environments pinned to WebSockets
  12 and Pillow 11.3. Rich is no longer a dependency, Pygments moved to the
  `docs` extra, and Viser panes use the new `httpcore` dependency.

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
