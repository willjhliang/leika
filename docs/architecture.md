# Architecture

This page records the design decisions behind Leika and their reasons, for
contributors. Leika is one Python server and one generated, single-file React
client. HTTP serves the client from memory, with a precomputed gzip copy, and a
binary msgpack websocket carries typed messages both ways; large payloads are
zstd-compressed.

The client offers a protocol fingerprint, a hash of the package version and the
message schema, as its WebSocket subprotocol. The server closes a connection
whose fingerprint differs from its own, so a page built from other code is
turned away instead of misreading messages.

## Who owns what

Python owns page existence and names, pane existence and content, visibility,
and each pane's first placement. The browser owns the selected page and, after
first placement, the arrangement within every page: splits, swaps, sizes and
zoom. Selecting a page only subscribes the connection to that page's pane
payloads; it runs no Python callback.

Each page's controls and commands live in a root container whose ID derives
from its `page_id` (`page:<page_id>`), so renaming a page keeps them, and
`client.gui` adds to the default page's root. GUI state is small, so every
browser receives every page's controls and keeps them mounted, which preserves
folders, tabs and half-typed fields across page switches.

Leika trusts its own server and the program using it, so GUI elements, pages,
panes and their content have no Leika-imposed limits. Only what a browser sends
is bounded; see [Bounds on browser input](#bounds-on-browser-input).

## Messages

Every message is a dataclass under one `Message` base in `_messages.py`, from
which `make generate` writes the client's `WebsocketMessages.ts`. An outbound
message is checked against its annotations and encoded once when queued; the
queue keeps those bytes and their routing, so a broadcast is serialized once
for every client. An inbound message is decoded and validated against the
schema before any handler sees it.

A pane or GUI change queues its message before it commits the handle's state,
so a failed queue leaves the handle unchanged. Every GUI handle, from controls
to notifications, shares one state record and one change path: validate a
candidate state, queue one message, commit. Programmatic value changes then run
the input's callbacks on the event loop in the order the changes were made.
Removing a handle sends one message listing every descendant, so the browser
needs no tree walk.

Persistent messages are retained for clients that connect later. A queued
message replaces an older one with the same redundancy key: lifecycle messages
derive theirs from the entity, so repeated updates to the same properties
coalesce to the newest value, and a removal purges its entity's retained
messages. Tabs keep a flat lifecycle, with the group's declaration retained
apart from each tab's create, update and remove records, so every replay prefix
is valid. Pane placement declarations have their own lifecycle too, which
preserves first-layout order while renderer declarations replace their
predecessors. The server queues its GUI, workspace and default page before it
starts listening, so no browser sees a partial workspace.

`server.atomic()` holds every message queued inside it until the outermost
block exits, in order. The result may still span several transport windows, so
it is not a browser transaction or a delivery acknowledgement, and `flush()`
only skips the batching delay.

## Flow

Each browser receives workspace metadata and every page's GUI, but pane
payloads only for its selected page. A page switch sends a generation-tagged
subscription; the server replays that page's retained state and then streams
its live updates, and the browser applies pane messages only from the stream
it subscribed to, so stale frames from a rapid switch are ignored. During the
switch one stale model, the cached target or the outgoing page, may stay
visible but inert while the target replays into separate staging state, which
the matching `Ready` message promotes at once. The browser may keep one
inactive page's model as a warm cache, without renderer DOM or Viser
connection.

A GUI input updates the browser's state before its event reaches Python. Python
then updates the handle and broadcasts it to the other clients but not back to
the source, so a fast slider does not flicker through an older round trip.

Each outbound producer, the connection's own and the broadcast one, sends a
WebSocket ping after its batch and sends nothing more until the pong. One batch
per producer is in flight, and updates waiting meanwhile coalesce to their
newest values, so stale frames cannot build up on a slow link, at the cost of a
round trip per batch. The pong acknowledges bytes, not rendering. A window
carries at most 128 messages, closing once its encoded messages pass 8 MiB. The
browser decodes each frame as it arrives and applies the queued messages once
per animation frame, or on a short timer while the tab is hidden.

After a retryable connection loss, the browser keeps the displayed page while
a fresh catalog and page stream replay. Panes whose IDs and sources match keep
their mounted elements, including local video playback and Viser's iframe, but
replayed state wins: removed panes disappear, changed sources update, and a
different server or workspace clears the page. Transfers and GUI controls
reset per connection.

A pane handle keeps its identity while its renderer changes. Content is
prepared outside the registry lock; the commit then checks that no other
replacement happened meanwhile, queues the new renderer, and releases the old
renderer's state, such as a Viser proxy route.

## Threads and modules

`leika._transport` is private. Its one worker thread runs the event loop and
closes every message buffer, the Viser proxy and the handler registry on
teardown. `Server` alone owns connect and disconnect callbacks and shutdown.
Synchronous callbacks and deferred file transfers share one 32-thread pool;
`stop()` waits for the worker, then cancels queued callbacks and lets running
ones finish.

Image, Plotly and Markdown preparation is shared by GUI controls and panes and
depends on neither. GUI plots and Plotly panes share one serializer, which
stores a figure's JSON and a private copy of its config, so the getter rebuilds
an independent figure. A figure without a template, or with Plotly's stock
default, is sent without one and follows the viewer's theme. The first figure
queues Plotly's browser runtime once, as a retained message.

In the browser, `createGuiState()` and `createViewportState()` build complete
GUI and viewport sessions without React, so tests drive the same actions and
persistence adapters the application uses. Views subscribe to state and invoke
actions, and `createViewer()` in `App.tsx` adds the transfer state beside the
sessions.

To add a pane renderer, prepare and validate the source in a shared Python
helper, publish a typed pane message, and add the browser renderer to
`PaneContent` in `ViewportPaneContent.tsx`, keeping its lifecycle out of workspace
gestures. To add a wire message, update the schema, run `make generate`, and
test both replay and live dispatch. HTTP host and origin decisions belong in
`HttpRequestPolicy`, retained runtime content in `HttpAssetRegistry`, and
responses in `HttpRequestHandler`.

## Bounds on browser input

A browser message is limited to 4 MiB, and once decoded to 100,000 values,
depth 64 and 4 MiB of strings and bytes. Each value is checked against the
control it targets, and a disabled, hidden or read-only input takes none: a
button takes only presses, an upload in flight aborts once its button stops
taking input, and a preview button stops reloading and watching its file. A
server admits at most 128 WebSocket connections.

Uploads go in acknowledged 512 KiB parts, at most 64 MiB each, one at a time
per browser and button. Downloads are flow-controlled to 8 MiB queued per
client, but the browser still assembles the whole file as a Blob, so serve very
large files from a dedicated endpoint. Each owner of a finished file (a save, a
link toast, a preview or the warm cache) revokes its own object URL. A
path-backed download streams from the file opened when the transfer starts:
replacing the path atomically leaves it intact, but editing the file in place
can change bytes not yet read, so pass `bytes` to fix a snapshot.

Runtime HTTP assets are at most 64 MiB each and share 128 MiB, beyond which the
oldest are evicted and their URLs answer 404. Previews render plain text, prose
and source up to 16 MiB and Markdown up to 1 MiB, to bound parsing and DOM
growth; past that the file can still be downloaded. Path-backed Markdown
streams its text first, then publishes its images' URLs in document order as
each becomes ready, at most 128 early per stream, and a stale stream cannot
update a newer preview. Cached documents remount in batches of 96 blocks.

The browser decodes every image itself; one it cannot decode shows its ordinary
broken-image state. Local Markdown image paths resolve from the document's
directory, or `add_text`'s `image_root`, with ordinary filesystem semantics, so
that directory does not restrict which local images a document can reference.
Markdown never fetches external images: only data images and Leika asset URLs
render inline.
