import { decode, encode } from "@msgpack/msgpack";
import { ZSTDDecoder } from "zstddec";

import { resetMarkdownDocumentCache } from "./components/markdownDocument";
import { connectionStats, emptyCounters } from "./connectionStats";
import {
  resetFilePreviewState,
  restoreFilePreview,
  resumeFilePreview,
  retainFilePreview,
} from "./filePreview";
import { handleMessages } from "./MessageHandler";
import {
  completeNotificationReplay,
  resetNotifications,
  retainNotifications,
} from "./notifications";
import {
  type ViewerContextContents,
  warnDisconnectedSend,
} from "./ViewerContext";
import { isViewportReplayed } from "./viewport/ViewportState";
import { LEIKA_PROTOCOL, type Message } from "./WebsocketMessages";

const RETRY_INTERVAL_MS = 1000;
/** A tunneled port can accept a connection that never opens. */
const OPEN_TIMEOUT_MS = 5000;
/** The server frames at least every 10 seconds (its keepalive), so a socket
 * silent this long died without its close reaching this browser, as when the
 * machine slept or a tunnel dropped. Long enough for a full frame to cross a
 * slow link. */
const SILENCE_LIMIT_MS = 30_000;
/** How often an open socket's silence is checked. */
const SILENCE_CHECK_MS = 1000;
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

/** Apply the messages the server wrote into the page, which name its
 * workspace and theme, so the first render already places the panel and
 * picks the scheme as the connection's replay will. They describe the server
 * that served the page, so a page told to connect elsewhere ignores them. */
export function applyPageMessages(
  viewer: ViewerContextContents,
  pageUrl: string,
): void {
  if (new URL(pageUrl).searchParams.has("websocket")) return;
  const element = document.getElementById("leika-page-messages");
  handleMessages(viewer, JSON.parse(element?.textContent || "[]") as Message[]);
}

// Ready before the first socket opens, so frames decode synchronously, in
// arrival order.
const zstd = new ZSTDDecoder();
const zstdReady = zstd.init();

/** Own the viewer's websocket until the returned function closes it: connect
 * at once, apply frames once the page's typeface is ready, retry while the
 * page is visible, replace
 * a socket that has gone silent, decode frames, apply their messages (each
 * frame's at once until the connection's replay is complete, then once per
 * animation frame), tell the server which page shows, and measure the
 * connection while someone watches. */
export function connectViewer(viewer: ViewerContextContents): () => void {
  const { server, useGui, guiActions, useViewport, viewportActions, mutable } =
    viewer;
  viewportActions.setPersistenceServer(server);
  // A replay's first frames render as they arrive, so their text must find
  // its face loaded: a face otherwise starts loading only once text is laid
  // out in it, and the panel would paint in the fallback font, then reflow.
  // The Latin face comes inside the stylesheet, so this waits on no request;
  // a face that fails to load leaves the fallback.
  const fontReady = document.fonts
    .load(`1em ${getComputedStyle(document.documentElement).fontFamily}`)
    .catch(() => undefined);
  let active = true;
  let socket: WebSocket | null = null;
  let connected = false;
  let retryAllowed = true;
  let retryTimer: ReturnType<typeof setInterval> | null = null;
  // On the wall clock, which runs on while the machine sleeps; timers and
  // `performance.now()` may not.
  let lastFrameMs = 0;
  /** The page the server was last told this browser shows, null for none
   * while the tab is hidden, or undefined before this connection told it. */
  let viewedPageId: string | null | undefined;
  // Counted for the life of the page, across reconnects.
  const counters = emptyCounters(performance.now());
  let opened = 0;
  let statsTimer: ReturnType<typeof setInterval> | null = null;
  // The socket opens without waiting for the decoder and the face, so its
  // handshake overlaps the first render; frames arriving before both are
  // ready wait here, in order.
  let decoding = false;
  let heldFrames: ArrayBuffer[] = [];
  /** Whether this connection's replay has settled what the last connection,
   * or a page reload, left open. */
  let settled = false;

  // Until the replay is complete, each frame applies as it arrives, so what
  // came first, such as the panel, renders before the rest. Then a burst
  // of frames applies once, on the next animation frame; a timer drains
  // hidden tabs, which get no animation frames.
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
    const { workspaceId } = useGui.get();
    handleMessages(viewer, messages);
    // Another workspace's GUI shows as it arrives, like its panes.
    if (useGui.get().workspaceId !== workspaceId) guiActions.release();
    // The replay ends after all the GUI the server held when it began.
    if (!isViewportReplayed(useViewport.get())) return;
    guiActions.completeReplay();
    if (!settled) settle();
  };

  /** Close the kept notifications the replay did not show again, and ask a
   * stranded preview's button for its file, if the button still takes
   * presses. */
  const settle = () => {
    settled = true;
    completeNotificationReplay();
    const sourceUuid = resumeFilePreview((uuid) => {
      const config = viewer.useGuiConfig.get(uuid);
      return (
        config?.type === "GuiButtonMessage" &&
        config.props._prefetch &&
        config.props.visible &&
        !config.props.disabled
      );
    });
    if (sourceUuid !== null)
      mutable.current.sendMessage({
        type: "GuiPreviewReloadMessage",
        uuid: sourceUuid,
      });
  };

  /** End the connection's work. `retain` keeps the GUI, the pages, the
   * notifications and the file preview on screen until the next
   * connection's replay updates them. */
  const resetConnection = (retain: boolean) => {
    viewedPageId = undefined;
    settled = false;
    cancelDrain();
    queue = [];
    heldFrames = [];
    if (retain) {
      guiActions.retain();
      viewportActions.reconnect();
      retainNotifications();
      retainFilePreview();
    } else {
      guiActions.resetGui();
      viewportActions.clearPages();
      resetNotifications();
      resetFilePreviewState();
    }
    mutable.current.downloads.reset();
    mutable.current.uploads.reset(
      "The connection dropped during the upload. Try again.",
    );
    resetMarkdownDocumentCache();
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
    counters.connectedSinceMs = null;
    retryAllowed = retry;
    resetConnection(active && retry);
    mutable.current.sendMessage = warnDisconnectedSend;
    useGui.set({ connectionError: error });
    updateRetries();
  };

  /** Close the socket without awaiting its close event, which its handlers
   * then ignore: a peer that has gone holds a close handshake for a minute. */
  const dropSocket = () => {
    const dropped = socket;
    socket = null;
    dropped?.close();
  };

  const dropSilentSocket = () => {
    if (!connected || Date.now() - lastFrameMs < SILENCE_LIMIT_MS) return;
    dropSocket();
    disconnected(true, null);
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
      lastFrameMs = Date.now();
      connected = true;
      retryAllowed = true;
      resetConnection(true);
      useGui.set({ websocketState: "connected", connectionError: null });
      updateRetries();
      mutable.current.sendMessage = senderFor(ws);
    };

    ws.onmessage = (event: MessageEvent<ArrayBuffer>) => {
      if (ws !== socket) return;
      lastFrameMs = Date.now();
      if (decoding) receive(event.data);
      else heldFrames.push(event.data);
    };

    ws.onclose = (event) => {
      clearTimeout(timeout);
      if (ws !== socket) return;
      socket = null;
      // 1002: the server refused this bundle's protocol.
      if (event.code !== 1002)
        return disconnected(true, useGui.get().connectionError);
      const error = `Connection rejected: ${event.reason}`;
      console.warn(`${error}. Client protocol: ${LEIKA_PROTOCOL}`);
      disconnected(false, error);
    };
  }

  /** Decode one frame of the current socket and apply or queue its messages. */
  function receive(frame: ArrayBuffer) {
    const receivedMs = performance.now();
    counters.bytesReceived += frame.byteLength;
    const messages = decodeHybridMessage(frame, zstd);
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
    // A keepalive's frame is empty, and a pong's applies nothing.
    if (queue.length === 0) return;
    if (!isViewportReplayed(useViewport.get())) return drain();
    if (drainFrame !== null) return;
    drainFrame = requestAnimationFrame(drain);
    drainTimer = setTimeout(drain, 100);
  }

  /** Tell the server the page this browser shows, once the catalog has
   * chosen one, or none while the tab is hidden, so it holds back the
   * content those pages replace meanwhile. */
  const sendPageView = () => {
    const { activePageId, catalogReady } = useViewport.get();
    if (!connected || !catalogReady || activePageId === null) return;
    const pageId = document.visibilityState === "hidden" ? null : activePageId;
    if (pageId === viewedPageId) return;
    viewedPageId = pageId;
    mutable.current.sendMessage({ type: "PageViewMessage", page_id: pageId });
  };
  const unsubscribePages = useViewport.subscribe(sendPageView);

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

  // After a sleep the check's overdue tick, or the page showing again, finds
  // the socket silent since before it, and replaces it at once.
  const silenceTimer = setInterval(dropSilentSocket, SILENCE_CHECK_MS);
  const onVisibilityChange = () => {
    dropSilentSocket();
    updateRetries();
    sendPageView();
  };
  document.addEventListener("visibilitychange", onVisibilityChange);
  // A preview a page reload closed shows again at once, waiting for the
  // replay.
  restoreFilePreview();
  updateRetries();
  void Promise.all([zstdReady, fontReady]).then(() => {
    if (!active) return;
    decoding = true;
    const frames = heldFrames;
    heldFrames = [];
    frames.forEach(receive);
  });
  return () => {
    active = false;
    document.removeEventListener("visibilitychange", onVisibilityChange);
    clearInterval(silenceTimer);
    if (statsTimer !== null) clearInterval(statsTimer);
    unsubscribePages();
    unsubscribeStats();
    dropSocket();
    connectionStats.forget();
    disconnected(false, null);
  };
}
