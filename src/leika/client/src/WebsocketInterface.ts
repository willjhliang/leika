import { decode, encode } from "@msgpack/msgpack";
import { ZSTDDecoder } from "zstddec";

import { resetMarkdownDocumentCache } from "./components/markdownDocument";
import { connectionStats, emptyCounters } from "./connectionStats";
import { resetFilePreviewState } from "./filePreview";
import { handleMessages } from "./MessageHandler";
import { resetNotifications } from "./notifications";
import {
  type ViewerContextContents,
  warnDisconnectedSend,
} from "./ViewerContext";
import { LEIKA_PROTOCOL, type Message } from "./WebsocketMessages";

const RETRY_INTERVAL_MS = 1000;
/** A tunnelled port can accept a connection that never opens. */
const OPEN_TIMEOUT_MS = 5000;
/** How often a watched connection is pinged and reported on. */
const STATS_INTERVAL_MS = 1000;
/** Round trips kept for the median: half a minute's worth. */
const ROUND_TRIP_WINDOW = 30;

export interface HybridZstdDecoder {
  decode(data: Uint8Array, decompressedSize: number): Uint8Array;
}

/** Decode one server frame: its decompressed size as a little-endian uint64,
 * then a zstd frame of the MessagePack array of its messages. */
export function decodeHybridMessage(
  buffer: ArrayBuffer,
  zstdDecoder: HybridZstdDecoder,
): Message[] {
  const size = Number(new DataView(buffer).getBigUint64(0, true));
  return decode(
    zstdDecoder.decode(new Uint8Array(buffer, 8), size),
  ) as Message[];
}

// Ready before the first socket opens, so frames decode synchronously, in
// arrival order.
const zstd = new ZSTDDecoder();
const zstdReady = zstd.init();

/** Own the viewer's websocket until the returned function closes it: connect,
 * retry while the page is visible, decode frames, apply their messages once
 * per animation frame, and measure the connection while someone watches. */
export function connectViewer(viewer: ViewerContextContents): () => void {
  const { server, useGui, useViewport, viewportActions, mutable } = viewer;
  viewportActions.setPersistenceServer(server);
  let active = true;
  let socket: WebSocket | null = null;
  let connected = false;
  let retryAllowed = true;
  let retryTimer: ReturnType<typeof setInterval> | null = null;
  let requestedPageId: string | null = null;
  let pageGeneration = 0;
  // Counted for the life of the page, across reconnects.
  const counters = emptyCounters(performance.now());
  let opened = 0;
  let statsTimer: ReturnType<typeof setInterval> | null = null;

  // A burst of frames applies once, on the next animation frame; a timer
  // drains hidden tabs, which get no animation frames.
  let queue: Message[] = [];
  let drainFrame: number | null = null;
  let drainTimer: ReturnType<typeof setTimeout> | undefined;
  const cancelDrain = () => {
    if (drainFrame !== null) cancelAnimationFrame(drainFrame);
    clearTimeout(drainTimer);
    drainFrame = null;
  };
  const drain = () => {
    cancelDrain();
    const messages = queue;
    queue = [];
    handleMessages(viewer, messages);
  };

  const resetConnection = (retainPanes: boolean) => {
    requestedPageId = null;
    cancelDrain();
    queue = [];
    viewer.guiActions.resetGui();
    if (retainPanes) viewportActions.reconnect();
    else viewportActions.resetPanes();
    mutable.current.downloads.reset();
    mutable.current.uploads.reset("The connection changed during the upload.");
    resetFilePreviewState();
    resetMarkdownDocumentCache();
    resetNotifications();
  };

  const updateRetries = () => {
    const retry =
      active &&
      retryAllowed &&
      !connected &&
      document.visibilityState !== "hidden";
    if (!connected)
      useGui.set({ websocketState: retry ? "reconnecting" : "inactive" });
    if (retry && retryTimer === null) {
      retryTimer = setInterval(connect, RETRY_INTERVAL_MS);
      connect();
    } else if (!retry && retryTimer !== null) {
      clearInterval(retryTimer);
      retryTimer = null;
    }
  };

  const disconnected = (retry: boolean, error: string | null) => {
    connected = false;
    retryAllowed = retry;
    resetConnection(active && retry);
    mutable.current.sendMessage = warnDisconnectedSend;
    useGui.set({ connectionError: error });
    updateRetries();
  };

  /** A sender belongs to one socket: work still holding it after a
   * reconnect drops its sends rather than reaching the new connection. */
  const senderFor = (target: WebSocket) => (message: Message) => {
    if (target.readyState !== WebSocket.OPEN) {
      counters.droppedSends += 1;
      return;
    }
    const encoded = encode(message);
    target.send(encoded);
    counters.bytesSent += encoded.byteLength;
    counters.messagesSent += 1;
  };

  /** Open a socket unless one is already connecting or open. Its handlers
   * ignore it once another socket has replaced it. */
  function connect() {
    if (socket !== null && socket.readyState <= WebSocket.OPEN) return;
    // Names the protocol this bundle was built against; the server refuses
    // any other.
    const ws = new WebSocket(server, [`leika-${LEIKA_PROTOCOL}`]);
    ws.binaryType = "arraybuffer";
    socket = ws;
    const timeout = setTimeout(() => ws.close(), OPEN_TIMEOUT_MS);

    ws.onopen = () => {
      clearTimeout(timeout);
      if (ws !== socket) return;
      counters.connectedSinceMs = performance.now();
      counters.reconnects = opened;
      opened += 1;
      connected = true;
      retryAllowed = true;
      resetConnection(true);
      useGui.set({ websocketState: "connected", connectionError: null });
      updateRetries();
      mutable.current.sendMessage = senderFor(ws);
    };

    ws.onmessage = (event: MessageEvent<ArrayBuffer>) => {
      if (ws !== socket) return;
      const receivedMs = performance.now();
      counters.bytesReceived += event.data.byteLength;
      const messages = decodeHybridMessage(event.data, zstd);
      counters.messagesReceived += messages.length;
      for (const message of messages) {
        // Answers to the statistics pings stop here.
        if (message.type !== "ServerPongMessage") queue.push(message);
        else {
          counters.roundTripsMs.push(receivedMs - message.sent_ms);
          if (counters.roundTripsMs.length > ROUND_TRIP_WINDOW)
            counters.roundTripsMs.shift();
        }
      }
      if (drainFrame !== null) return;
      drainFrame = requestAnimationFrame(drain);
      drainTimer = setTimeout(drain, 100);
    };

    ws.onclose = (event) => {
      clearTimeout(timeout);
      if (ws !== socket) return;
      socket = null;
      counters.connectedSinceMs = null;
      // 1002: the server refused this bundle's protocol.
      if (event.code !== 1002)
        return disconnected(true, useGui.get().connectionError);
      const error = `Connection rejected: ${event.reason}`;
      console.warn(`${error}. Client protocol: ${LEIKA_PROTOCOL}`);
      disconnected(false, error);
    };
  }

  const unsubscribePages = useViewport.subscribe(() => {
    const { activePageId, catalogReady } = useViewport.get();
    if (
      !connected ||
      !catalogReady ||
      activePageId === null ||
      activePageId === requestedPageId
    )
      return;
    requestedPageId = activePageId;
    pageGeneration += 1;
    viewportActions.beginPageSubscription(activePageId, pageGeneration);
    mutable.current.sendMessage({
      type: "PageSubscribeMessage",
      page_id: activePageId,
      generation: pageGeneration,
    });
  });

  // The connection is pinged only while something watches it. Each tick
  // reports the round trip the previous tick's ping measured.
  const reportStats = () => {
    if (connected)
      mutable.current.sendMessage({
        type: "ClientPingMessage",
        sent_ms: performance.now(),
      });
    counters.atMs = performance.now();
    connectionStats.record({
      ...counters,
      roundTripsMs: [...counters.roundTripsMs],
    });
  };
  const updateWatching = () => {
    const watching = connectionStats.store.get().watchers > 0;
    if (watching === (statsTimer !== null)) return;
    if (watching) {
      // The timer first: a report notifies the store this listens to.
      statsTimer = setInterval(reportStats, STATS_INTERVAL_MS);
      reportStats();
    } else {
      clearInterval(statsTimer!);
      statsTimer = null;
      counters.roundTripsMs.length = 0;
    }
  };
  const unsubscribeStats = connectionStats.store.subscribe(updateWatching);
  updateWatching();

  void zstdReady.then(() => {
    if (!active) return;
    document.addEventListener("visibilitychange", updateRetries);
    updateRetries();
  });
  return () => {
    active = false;
    document.removeEventListener("visibilitychange", updateRetries);
    if (statsTimer !== null) clearInterval(statsTimer);
    unsubscribePages();
    unsubscribeStats();
    const closing = socket;
    socket = null;
    closing?.close();
    connectionStats.forget();
    disconnected(false, null);
  };
}
