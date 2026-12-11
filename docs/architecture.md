# Architecture

Leika has one Python server and one generated, single-file React client.
HTTP serves the client bundle; a binary msgpack websocket carries typed
messages in both directions. Large payloads use zstd compression and uploads
are chunked.

The bundled client offers one protocol fingerprint, a hash of the package
version and the generated message schema, as its WebSocket subprotocol. The
server closes a connection whose fingerprint differs from its own with a
"Protocol mismatch" reason, so a page built from other code is turned away
instead of misreading messages. A server admits at most 128 active WebSocket
connections.

The server binds to `0.0.0.0` by default and has no password unless one is
configured. Use `host="127.0.0.1"` for same-machine access, or set `password=`
and provide a protected transport when other machines can reach it. See
[Remote access](remote-access.md) for the complete security model.

## Code organization

The public Python surface is collected in `leika/__init__.py`. Internal modules
follow ownership boundaries so a new renderer, transport policy, or state
transition has a clear home.

| Responsibility | Python modules |
| --- | --- |
| Workspace composition, client lifecycle, and broadcast operations | `_server.py` |
| One browser's GUI, outgoing transfers, and transfer cancellation | `_client_handle.py` |
| GUI creation, callbacks, and synchronized handles | `_gui_api.py`, `_gui_handles.py`, `_notification_handle.py` |
| Page catalog, pane handles, and pane update transactions | `_pages.py`, `_panes.py` |
| Renderer preparation shared by GUI controls and panes | `_image_encoding.py`, `_plotly.py`, `_markdown.py` |
| Typed wire schema, its codec, and the generated client contract | `_messages.py`, `_transport/_typescript.py` |
| WebSocket lifecycle, dispatch, replay, and flow control | `_transport/_websocket.py`, `_transport/_message_buffer.py` |
| HTTP request policy, password gate, routing, assets, and the Viser proxy | `_transport/_http_security.py`, `_transport/_auth.py`, `_transport/_http.py`, `_transport/_http_assets.py`, `_transport/_viser_proxy.py` |
| File-send argument checks and chunked file sources | `_file_transfer.py` |

`Server` composes the public APIs and shared resources. `ClientHandle` depends
on the server only for its instance's services and type annotations; the server
creates and retires clients. Renderer preparation does not depend on GUI
handles or pane registries; both kinds of surface call those shared helpers
directly. A pane or GUI change queues its message before it commits the
handle's state, so a failed queue leaves the handle unchanged.

Every GUI handle -- controls, containers, tabs, modals, commands and
notifications -- shares one state record and one change path: the handle's
validation normalizes a candidate state, one message is queued, and the state is
committed. Programmatic value changes then run the input's callbacks on the
event loop in the order the changes were made. Removal sends one message listing
every descendant, so the browser needs no tree walk, and retires the subtree in
Python. A removed handle keeps its last state for reading and refuses updates.

`leika._transport` is private. `Server` alone owns connect and disconnect
callbacks and shutdown; the transport runs one worker thread whose teardown
closes every message buffer, the Viser proxy, and the handler registry. The
server queues its GUI, workspace, and default page before it starts listening,
so no browser sees a partial workspace. Synchronous callbacks and deferred
file transfers share one 32-thread pool. `stop()` waits for the worker (from a
helper thread when called on the worker itself), then cancels queued callbacks
and lets running ones finish. Request
policy owns accepted host and proxy rules, and the HTTP handler serves the
single-file client from memory with a precomputed gzip copy, rereading it when
the file changes.

Every message type is a dataclass under the one `Message` base in
`_messages.py`. An outbound message is checked against its annotations and
encoded once when it is queued. The queue keeps only those bytes and their
routing, and each outgoing window frames them, so a broadcast is serialized once
for every client. A browser's message is decoded
and validated against the schema before any handler sees it.

| Responsibility | Browser modules, relative to `client/src/` |
| --- | --- |
| Application composition and stable viewer ownership | `App.tsx`, `ViewerProvider.tsx`, `ViewerContext.ts` |
| GUI and viewport sessions with independently callable actions | `ControlPanel/GuiState.ts`, `viewport/ViewportState.ts` |
| Store subscriptions and React selectors | `store.ts` |
| WebSocket connection, frame decoding, and dispatch | `WebsocketInterface.tsx`, `hybridMessageDecode.ts`, `MessageHandler.tsx` |
| Workspace placement and pointer gestures | `viewport/ViewportWorkspace.tsx`, `viewport/layoutModel.ts`, `viewport/gridLayout.ts` |
| Pane chrome, loading state, and renderer selection | `viewport/ViewportPaneHost.tsx`, `viewport/ViewportPaneLoadingOverlay.tsx`, `viewport/ViewportPaneRenderer.tsx` |
| Image, Matplotlib, Plotly, and Viser rendering | The corresponding `viewport/Viewport*Renderer.tsx` modules |
| Browser-local video clocks, groups and media lifecycle | `viewport/videoPlayback.ts`; control-panel and fullscreen controls subscribe to the same controller, and `viewport/videoTimeline.ts` reports a group's presented frames to Python |
| Control-panel placement and presentation | `ControlPanel/` |

`createGuiState()` and `createViewportState()` construct complete sessions
without mounting React. Their hooks own one session per mounted viewer, and
`ViewerProvider` owns the transfer brokers alongside those sessions.
Views subscribe to state and invoke actions; the state engines can be tested
with the same actions and persistence adapters used by the application.

Generated message definitions, icons, and vendored UI primitives come from
their generators. Build and release tooling stay separate from runtime
orchestration; see [Development](development.md) for their entry points.

## State flow

1. Python creates named pages with page-scoped panes and GUI handles, then
   queues typed lifecycle messages.
2. Persistent messages are retained for clients that connect later. A queued
   message replaces an older one with the same redundancy key: lifecycle
   messages derive theirs from the entity, so repeated updates to the same
   properties coalesce to the newest value, and a removal purges its entity's
   retained messages. Other messages keep their order unless they declare a
   key.
3. Each browser receives workspace-global metadata and every page's GUI
   state, but pane payloads only for its selected page. It applies each
   received batch in order and keeps an independent pane layout for every page.
4. Changing pages sends an internal, generation-tagged subscription. The
   server replays retained state for that page, then streams its live updates;
   the browser applies pane messages only to the stream it subscribed to, so
   stale frames from a rapid switch are ignored.
5. GUI input changes update local state optimistically before the event is sent
   to Python.
6. Python updates the authoritative handle and broadcasts it to the other
   clients. The source client is excluded from that echo, preventing a fast
   slider from flickering through an older round-trip value.

On a retryable connection loss, the viewport retains its displayed page in the
existing transition slot while a fresh catalog and page stream replay.
Matching pane IDs and renderer sources keep their mounted browser elements,
including local video playback state and Viser's iframe. Replayed state remains
authoritative: removed panes disappear, changed sources update, and a different
server or workspace clears the retained page. Transfers and GUI controls still
reset per connection.

Named pages partition the viewport state and the GUI tree. GUI state is small,
so every page's controls reach every browser, which keeps them all mounted and
shows the selected page's; a page switch keeps folders, tabs and half-typed
fields as they were. Inactive-page pane state remains retained on the server,
but its payload is not serialized or sent to that browser until the page is selected.
The browser preserves every page's layout and may retain one inactive page's
detached source model as a warm cache. That hidden cache has no renderer DOM or
Viser connection. During a switch exactly one stale model -- the cached target,
or the outgoing page on a cold miss -- may remain visibly mounted but inert
while the authoritative target replays into separate staging state. Matching
`Ready` atomically promotes that state.

`server.atomic()` is a queue-emission barrier: no message queued inside it is
emitted until the outermost context exits, and message order is preserved.
The result may then be split into several transport windows, so
the context is not a browser transaction, an all-or-nothing operation, or a
delivery/render acknowledgement. `flush()` only requests an immediate outbound
window by bypassing the batching delay; it is not a delivery or render barrier.

Each outbound producer waits for a WebSocket pong after sending its batch.
Because the pong follows that batch on the wire, only one batch per producer is
in flight; updates waiting in the message buffer still coalesce to their newest
values. The two producers (connection-local and broadcast) and each connected
client advance independently. This keeps stale frames from building up on slow
links at the cost of a round trip per batch. It acknowledges byte delivery, not
rendering; connection keepalive and shutdown own timeouts.

Tabs use an explicit flat lifecycle. A tab group's declaration is retained
separately from each tab's create, update, and remove records, so every replay
prefix is valid and tabs keep their order. This is an internal contract between
a server and the client built from the same code.

## Bounds on browser input

Leika trusts its own server and the Python program using it, so GUI elements,
pages, panes, and their content have no Leika-imposed limits. What a browser
sends to Python is validated and bounded.

Browser-to-server protocol messages are limited to 4 MiB, and each decoded
message to 100,000 values, depth 64, and 4 MiB of strings and bytes. Each
browser value is checked against the control it targets, and a disabled,
hidden, or read-only input takes no new value: a button takes only presses, an
upload in flight aborts once its button stops taking input, and a preview
button's reloads and file watches stop with it.

In the other direction, a server-to-browser window carries at most 128 messages
and takes no more once its encoded messages pass 8 MiB. The browser opens the socket on the page's
main thread, decodes each frame as it arrives, and applies the queued messages
once per animation frame (or on a short timer while the tab is hidden).

Uploads are paced in acknowledged 512 KiB parts and capped at 64 MiB each,
with one upload at a time per browser and upload button.

Runtime HTTP assets are capped at 64 MiB each; their immutable snapshots
share 128 MiB, beyond which the oldest registrations are evicted and their URLs
answer 404.

Downloads are stream-flow-controlled to an 8 MiB queued budget per server
client, but browser save and link flows still assemble the complete file as a
Blob in memory; use a dedicated streaming endpoint for very large files. Each
owner of a completed file -- a save, a link toast, a preview, or the warm cache
-- revokes its own object URL when it closes.

A path-backed download is a live descriptor stream: atomically replacing the
path leaves an already-open transfer stable, while modifying the same file in
place can change bytes the transfer has not read yet. Windows may refuse to
replace a path while this standard file handle remains open. Pass immutable
`bytes` when the complete snapshot must be fixed at the time the download
begins.

Plain-text, prose, and source previews render through 16 MiB; Markdown renders
through 1 MiB to bound parse and DOM expansion. The Blob remains available to
download when inline rendering is declined. Path-backed Markdown streams its
text first, then publishes validated image URLs in document order as each
snapshot becomes ready. Up to 128 early image resolutions belong to each text
stream (bounded source/asset URLs); stale streams cannot update a new preview.
The final transfer remains the complete downloadable document. Reopened cached
documents mount in batches of 96 blocks; following an internal link completes
mounting before resolving its target. Markdown images load lazily.

The browser waits for the Plotly runtime the server sends and renders each
figure as it arrives.

The browser decodes every received image itself; one it cannot decode shows its
ordinary broken-image state. Local Markdown image paths resolve from the document
directory (or `add_text`'s `image_root`) with ordinary filesystem semantics,
including parent directories, absolute paths, and symlinks. This base directory
does not restrict which local images a document can reference.
Markdown does not fetch external images; only a data image or a Leika asset
URL renders inline, and an asset URL carries its measured size.

GUI plots and Plotly panes share one serializer. Adding or assigning a figure
stores its JSON with a private copy of the config, and the getter rebuilds an
independent figure from it. A figure without a template, or with Plotly's stock
default, is sent without one and follows the viewer's light or dark theme. The
first figure queues Plotly's browser runtime once, as a retained message that
later browsers receive on connect.

Plotly figures and configuration remain trusted, server-authored input to a
third-party renderer and may intentionally reference external maps or images. Likewise, `GuiApi.add_html`
injects trusted raw HTML without sanitization; callers must sanitize untrusted
content first.

## Workspace ownership

Python owns page existence and names, pane existence and content, visibility,
and each pane's initial placement hint. The browser owns the selected page and
the user's arrangement within every page after that: splits, swaps, resizes,
and the pane each page has zoomed. Selection is per viewer; changing it does
not change what another viewer sees. It sends only an internal transport
subscription so the server can route pane payloads; it does not dispatch a
Python application event or callback.

Pages scope the visualization viewport and the control panel's contents. Each
page's GUI places its top-level controls and its commands in a root container
whose ID derives from the `page_id` (`page:<page_id>`), so renaming a page
keeps them. The browser shows the selected page's root, and its command palette
and hotkeys offer the commands that name that root. Each `client.gui` adds to
the default page's root. Modals, notifications, the theme, and the control
panel's own placement, width, and collapsed state are workspace-global.
Switching pages therefore changes the selected page tab, the panes on the
canvas, and the panel's controls, without moving the panel.

On desktop, the control panel is a sidebar docked to the left or right edge, or
a window floating over the canvas. Docked, it takes its width from the canvas,
and collapsing it gives that width back, leaving its header in the corner it was
docked to, in the page tabs' row when there is one. A collapsed control panel
fades to its connection badge one second after the pointer leaves. Hovering the
badge restores the header. Keyboard focus and open settings or connection
popouts keep it visible; the faded header lets pointer input reach the canvas
underneath. On a phone the controls are a bottom sheet instead.

The panel header holds the connection status, which opens this browser's
measurements of the link, a command-palette button while the selected page has
commands, and the settings gear. Settings are display preferences
kept by the browser for every Leika server it opens: Theme (Auto, Light, or
Dark, whose selection `configure_theme(theme=...)` also sets), Pane titles,
Pane style, Accent color, and Image fit for image panes that did not choose a
fit. Pane style is Comfortable, separate rounded pane cards with a strip of
window chrome between them, or Compact, one shared surface divided by
hairlines, with shorter pane headers and page tabs.

Pane layouts are stored under a browser key containing the server
URL, `workspace_id`, and `page_id`. The selected `page_id` is stored separately
under the server URL and `workspace_id`, and so is the control panel's
arrangement once the viewer moves, resizes, or collapses it; until then the
panel follows `configure_theme(control_layout=...)`. These namespaces avoid
collisions between servers and pages. Stable `page_id` and `pane_id` values let
saved state recognize a page and its panes after a Python restart; display names
and pane titles may change without changing layout identity.

Public `workspace_id`, explicit `page_id`, and explicit `pane_id` values are
nonempty valid Unicode, at most 1,024 UTF-16 code units, and cannot be the
reserved JavaScript property names `__proto__`, `prototype`, or `constructor`.

A pane handle keeps its identity while its renderer changes. Content is
prepared outside the registry lock; the commit then checks that no other
replacement happened meanwhile, queues the new renderer, and releases the old
renderer's state, such as a Viser proxy route. Placement declarations have their own replay lifecycle, preserving initial
layout order while renderer declarations replace their previous payloads and
updates. Empty content uses that same path and allocates no renderer.

## Scope

Leika is a simple data workspace. The client carries GUI, control panel, layout,
image, SVG, video, and Plotly renderers and an embedding frame for Viser, which
back the pane types in [Panes](panes.md). Matplotlib sources are held weakly,
while ndarray and Plotly assignments store their own copies as described above.

External Viser pages embed as intentionally unsandboxed iframes because their
clients require scripts, workers, and storage. They use a no-referrer policy,
and cross-origin browser isolation helps, but a same-origin target has the
Leika page's authority. Embed only trusted Viser clients and URLs. Leika ships
no 3D code and does not wrap other tools' applications.
