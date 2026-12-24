---
title: Architecture
description: The design decisions behind Leika and their reasons, for contributors.
---

Leika is one Python server and one generated React client. The client is a
small page and the files it loads: its script, stylesheet and fonts, and the
Markdown preview's worker, which loads only when a streamed preview first needs
it. The server holds them in memory and compresses the text: a browser that
accepts Brotli gets the Brotli copies the build writes beside the scripts and
stylesheet, and other text is gzipped once. The page is revalidated by its
ETag, or never stored behind a password; every other file is cached for good
under a content-hashed name, so a page loads only the files built with it, and
a revisit loads none again. The stylesheet carries Geist's Latin subset, so the
first paint has it; the browser fetches another subset only when text needs it.

One websocket carries typed MessagePack messages both ways; each server frame
is a zstd-compressed batch. The client offers a protocol fingerprint, a hash of
the package version and the message schema, as its WebSocket subprotocol. The
server closes a connection whose fingerprint differs from its own, so a page
built from other code is turned away instead of misreading messages.

## State

Python owns the controls and, as [Pages and panes](panes.md) describes, the
pages, the panes, their content and where each pane first appears. Each browser
owns the rest, such as the selected page, pane arrangements, zoom and settings,
so selecting a page runs no Python callback. The browser keeps the selected
page, the arrangements and the settings for every visit. A tab keeps what its
viewer opened or closed through a page reload, as when a phone discards a
backgrounded tab: the button preview it showed, at the reader's place, its
zoomed panes, the folders its viewer opened or closed until Python opens or
closes them, and the notifications it closed. A new tab starts without them.

Each page's controls and commands live in a root container named
`page:<page_id>`, so renaming a page keeps them; `client.gui` adds to the
default page's root. GUI state is small, so every browser receives every page's
controls and keeps them mounted, which preserves folders and half-typed fields
across page switches. Collapsed folders, closed popups and forms, and hidden
controls also stay mounted, hidden, and a plot drawn while hidden draws once
shown. The panel's controls mount once and move between the desktop panel and
the phone's sheet as the width changes.

Leika trusts its own server and the program using it, so it does not limit the
GUI elements, pages and panes a program adds; its [limits](#limits) bound
browser input, transfers, assets and previews.

## Messages

Every message is a dataclass under one `Message` base in `_messages.py`, from
which `make generate` writes the client's `WebsocketMessages.ts`. An outbound
message is checked against its annotations and encoded once, when queued; the
queue keeps the bytes and their routing, so a broadcast is serialized once for
all clients, and a batch sent alike to several, such as every client caught up
with the broadcast, is compressed once. An inbound message is decoded and
validated against the schema before any handler sees it.

Every pane and GUI handle, notifications included, changes state the same way:
validate a candidate state, queue one message, then commit, so a failed queue
leaves the handle unchanged. Programmatic value changes run the input's
callbacks on the event loop in the order the changes were made. Removing a GUI
handle sends one message listing every descendant, so the browser needs no tree
walk. A pane handle keeps its identity while its renderer changes: content is
prepared outside the registry lock, and the commit checks that no other
replacement happened meanwhile, queues the new renderer, and releases the old
renderer's state, such as a Viser proxy route.

The broadcast queue retains persistent messages for clients that connect later.
A queued message replaces an older one with the same redundancy key: lifecycle
messages derive theirs from their entity, so repeated updates coalesce to the
newest value, and a removal purges its entity's retained messages. A pane's
placement has a lifecycle apart from its content, which keeps first-layout
order while new content replaces old. The server queues the workspace, GUI and
default page before it starts listening, so no browser sees a partial
workspace.

## Flow

### Replay and hidden pages

A browser receives every page's state once, when it connects: the server
replays what it retains, then a replay-complete message. Until that message, a
first load shows the panel but no page, so no page appears half-built. Every
page's panes are created then, or when Python adds them, and stay mounted for
the life of the page.

Every page is laid out at the workspace's size. A page not shown is hidden and
frozen: it keeps its elements, sizes, Viser connections and video positions,
and renders nothing until shown, when it renders its latest state once, so a
switch is instant and loads nothing. It keeps the size it was laid out at, so a
resize renders only the page shown, and takes the new size at once when it
next shows. Its playing videos pause, and resume where they were.

A hidden page also takes `content-visibility: hidden`, which skips its
rendering but keeps its layout. A Viser frame on it then runs no animation
frames in Chromium, so its scene draws nothing until shown; Firefox runs them
once a second, and WebKit keeps running them. Viser holds each update for its
next animation frame unless its document is hidden, so a proxied scene's
document reports itself hidden while its page is: Viser then applies each
update as it arrives, as in a hidden tab, and a streaming scene's memory stays
flat. A scene embedded by URL from another origin is out of Leika's reach and
holds its updates until shown. Viser counts a client once its camera first
reports, after the scene first draws, so a scene that loads on a hidden page
joins the Viser server's clients when the page first shows.

The browser tells the server which page it shows, or none while its tab is
hidden. After the replay, a page-scoped update to a pane the browser already
has waits while the browser shows another page, coalescing to the newest, and
showing the page sends what waited first. New panes, removals and each page's
list of pane IDs always go at once, so a new Viser scene starts loading on a
hidden page and nothing stale lingers. `pane.has_viewers` is true while the
pane is visible and some browser shows its page.

### GUI edits

A GUI input updates the browser's state before its event reaches Python, and
the event names the edit with a random number. Python answers every edit it
accepts, changes or refuses with an update to every client: the value it keeps,
and the latest edit it has answered from each connected client. Until an update
lists its latest edit of a control, a browser keeps its own value there, so a
fast slider does not flicker through older round trips; the update that lists
it sets Python's value, so every client ends where Python is. The answers ride
the GUI's ordered stream, and a newer answer that replaces a queued one still
lists the edits the older one answered.

### Pacing

Each outbound producer, the connection's own and the broadcast one, sends a
WebSocket ping after each batch and nothing more until the pong, which
acknowledges bytes, not rendering. With one batch per producer in flight,
updates waiting meanwhile coalesce, so stale frames cannot build up on a slow
link, at the cost of a round trip per batch. A replay sends all the state
retained when it began whatever the link, so its batches follow each other
without waiting; the batch that completes it waits for a pong.

An idle producer sends a new message at once. Otherwise each batch waits for
its slot: slots come 1/60 s apart, counted from the previous slot rather than
from a late send, and a batch may take its slot a quarter of that early, so a
stream of updates leaves at most 60 times a second and a steady 60 Hz stream
keeps every update. A flush or a page switch sends at once, and a batch it
sends early takes no slot. A batch carries at most 128 messages and 8 MiB of
them, or one larger message alone.

The browser opens its connection before its first render, so the handshake
overlaps it. It decodes each frame as it arrives once the page's typeface has
loaded, holding earlier frames until then. Until the replay is complete, it
applies each frame's messages at once, so the panel, which comes first,
renders before the panes, in its own face. Then it applies the queued messages
once per animation frame, so a burst renders once, or on a 100 ms timer while
the tab is hidden.

### Dead connections and reconnects

A connection that dies without its close reaching the browser, as a sleeping
laptop's or a dropped tunnel's does, still looks open there, and a browser can
neither send nor see WebSocket pings. So the server sends each connection an
empty frame every 10 seconds, straight to the socket, past the buffers and the
handlers, and the browser drops a socket that has carried nothing for 30
seconds and reconnects. It measures that on the wall clock, which runs on while
the machine sleeps, so a page waking from a longer sleep reconnects at once.
The 30 seconds let an 8 MiB batch cross a link of about 2 Mbit/s; a slower link
reconnects in the middle of one.

After a retryable connection loss, the browser keeps every page and pane on
screen, frozen, while the new connection replays, then shows the result at
once. Panes whose IDs and content are unchanged keep their elements and render
nothing, including a video's playback and Viser's iframe; otherwise replayed
state wins: removed panes and pages disappear, and changed content updates. A
different server or workspace clears the pages. The panel keeps the previous
connection's controls on screen, inert, until the new connection's have all
arrived and replace them at once; an image control whose bytes are unchanged
keeps its decoded image. Transfers reset per connection, but notifications
and the file preview stay on screen: a notification the replay does not show
again closes once the replay is complete, and a preview button's preview still
waiting for its file asks the new connection for it, as its Reload does, so the
button's callbacks run only for presses. A preview whose button is gone or
takes no presses keeps any file it has, and otherwise closes; a preview a page
reload reopened waits for its file the same way.

## Threads and modules

`leika._transport` is private. Its one worker thread runs the event loop and,
on teardown, closes every message buffer, the Viser proxy and the handler
registry. `Server` alone owns connect and disconnect callbacks and shutdown.
Synchronous callbacks and deferred file transfers share one 32-thread pool.

Image and Plotly preparation is shared by GUI controls and panes and depends on
neither. GUI plots and Plotly panes share one serializer, which stores a
figure's JSON and a private copy of its config, so the getter rebuilds an
independent figure. The first figure serves Plotly's browser runtime as a
pinned, gzipped HTTP asset, exempt from the asset cache's evictions, and queues
its URL once as a retained message, with the light and dark templates the
browser parses once for every plot. A browser loads the script once some page
has a plot, so a workspace without one never fetches it, and the HTTP cache
keeps it across visits.

In the browser, `createGuiState()` and `createViewportState()` build complete
GUI and viewport sessions without React, so tests drive the same actions and
persistence adapters the application uses. Views subscribe to state and invoke
actions. `createViewer()` in `index.tsx` adds settings and transfer state
beside the sessions, and `connectViewer()` in `WebsocketInterface.ts` connects
them.

- To add a pane renderer, prepare and validate the source in a shared Python
  helper, publish a typed pane message, and add the browser renderer to
  `PaneContent` in `ViewportPaneContent.tsx`, keeping its lifecycle out of
  workspace gestures.
- To add a wire message, update the schema, run `make generate`, and test both
  replay and live dispatch.
- HTTP host and origin decisions belong in `HttpRequestPolicy`, retained
  runtime content in `HttpAssetRegistry`, and responses in
  `HttpRequestHandler`.

## Limits

A browser message is limited to 4 MiB, and once decoded to 100,000 values,
depth 64 and 4 MiB of strings and bytes. Each value is checked against the
control it targets, and a disabled, hidden or read-only input takes none: a
button takes only presses, an upload in flight aborts once its button stops
taking input, and a preview button stops reloading and watching its file. A
server admits at most 128 WebSocket connections, proxied Viser ones included.

Uploads go in acknowledged 512 KiB parts, one at a time per browser and button.
Downloads are flow-controlled to 8 MiB queued per client, but the browser still
assembles the whole file as a Blob, so serve files too large for browser memory
from a dedicated endpoint. Each owner of a finished file (a save, a link toast
or a preview) revokes its own object URL. A path-backed download streams from
the file opened when the transfer starts: replacing the path atomically leaves
it intact, but editing the file in place can change bytes not yet read, so pass
`bytes` to fix a snapshot.

Runtime HTTP assets are at most 64 MiB each and share 128 MiB, beyond which the
oldest are evicted and their URLs answer 404. Previews render plain text and
HTML up to 16 MiB and Markdown up to 1 MiB, to bound parsing and DOM growth; a
larger file can still be downloaded. Path-backed Markdown streams its text
first, then publishes its images' URLs in document order as each becomes
ready, at most 128 early per stream, and a stale stream cannot update a newer
preview. Documents mount in batches of 96 blocks.

The browser decodes every image itself; one it cannot decode shows its ordinary
broken-image state. Local Markdown image paths resolve from the document's
directory, or `add_text`'s `image_root`, with ordinary filesystem semantics, so
that directory does not restrict which local images a document can reference.
Markdown never fetches external images: only data images and Leika asset URLs
render inline.
