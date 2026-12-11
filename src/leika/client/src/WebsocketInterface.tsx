import { encode } from "@msgpack/msgpack";
import React from "react";
import { ZSTDDecoder } from "zstddec";

import { connectionStats, emptyCounters } from "./connectionStats";
import { resetMarkdownDocumentCache } from "./components/markdownDocument";
import { resetFilePreviewState } from "./filePreview";
import { decodeHybridMessage } from "./hybridMessageDecode";
import { handleMessages } from "./MessageHandler";
import { resetNotifications } from "./notifications";
import { useViewer, warnDisconnectedSend } from "./ViewerContext";
import { LEIKA_PROTOCOL, type Message } from "./WebsocketMessages";

/** How often a watched connection is pinged and reported on. */
const STATS_INTERVAL_MS = 1000;
/** Round trips kept for the median: half a minute's worth. */
const ROUND_TRIP_WINDOW = 30;

// Ready before the first socket opens, so frames decode synchronously, in
// arrival order.
const zstd = new ZSTDDecoder();
const zstdReady = zstd.init();

/** Own the websocket: connect, retry while visible, decode frames, apply
 * their messages once per animation frame, and measure the connection. */
export function WebsocketMessageProducer() {
  const viewer = useViewer();
  const { server } = viewer;

  React.useEffect(() => {
    viewer.viewportActions.setPersistenceServer(server);
    let active = true;
    let socket: WebSocket | null = null;
    let connected = false;
    let retryAllowed = true;
    let retryTimer: ReturnType<typeof setInterval> | null = null;
    let requestedPageId: string | null = null;
    let pageGeneration = 0;

    // Counted for the life of the page, across reconnects.
    const counters = emptyCounters(performance.now());
    let connectionsOpened = 0;
    let statsTimer: ReturnType<typeof setInterval> | null = null;

    // A burst of frames applies once, on the next animation frame; a timer
    // drains hidden tabs, which get no animation frames.
    let queue: Message[] = [];
    let drainFrame: number | null = null;
    let drainTimer: ReturnType<typeof setTimeout> | null = null;
    const cancelDrain = () => {
      if (drainFrame !== null) cancelAnimationFrame(drainFrame);
      if (drainTimer !== null) clearTimeout(drainTimer);
      drainFrame = null;
      drainTimer = null;
    };
    const drain = () => {
      cancelDrain();
      const messages = queue;
      queue = [];
      handleMessages(viewer, messages);
    };
    const scheduleDrain = () => {
      if (drainFrame !== null) return;
      drainFrame = requestAnimationFrame(drain);
      drainTimer = setTimeout(drain, 100);
    };

    /** A sender belongs to one socket: work still holding it after a
     * reconnect drops its sends rather than reaching the new connection. */
    const senderFor =
      (target: WebSocket) =>
      (message: Message): void => {
        if (target.readyState !== WebSocket.OPEN) {
          counters.droppedSends += 1;
          return;
        }
        const encoded = encode(message);
        target.send(encoded);
        counters.bytesSent += encoded.byteLength;
        counters.messagesSent += 1;
      };

    const resetConnectionState = (retainPanes: boolean) => {
      requestedPageId = null;
      cancelDrain();
      queue = [];
      viewer.guiActions.resetGui();
      if (retainPanes) viewer.viewportActions.reconnect();
      else viewer.viewportActions.resetPanes();
      viewer.mutable.current.downloads.reset();
      viewer.mutable.current.uploads.reset(
        "The connection changed during the upload.",
      );
      resetFilePreviewState();
      resetMarkdownDocumentCache();
      resetNotifications();
    };

    const updateRetryInterval = () => {
      const shouldRetry =
        active &&
        retryAllowed &&
        !connected &&
        document.visibilityState !== "hidden";
      if (!connected) {
        viewer.useGui.set({
          websocketState: shouldRetry ? "reconnecting" : "inactive",
        });
      }
      if (shouldRetry && retryTimer === null) {
        retryTimer = setInterval(connect, 1000);
        connect();
      } else if (!shouldRetry && retryTimer !== null) {
        clearInterval(retryTimer);
        retryTimer = null;
      }
    };

    const markDisconnected = (retry: boolean, error: string | null) => {
      connected = false;
      retryAllowed = retry;
      resetConnectionState(active && retry);
      viewer.mutable.current.sendMessage = warnDisconnectedSend;
      viewer.useGui.set({ connectionError: error });
      updateRetryInterval();
    };

    /** Open a socket unless one is already connecting or open. */
    function connect() {
      if (socket !== null && socket.readyState <= WebSocket.OPEN) return;
      // Names the protocol this bundle was built against; the server refuses
      // any other.
      const ws = new WebSocket(server, [`leika-${LEIKA_PROTOCOL}`]);
      ws.binaryType = "arraybuffer";
      socket = ws;
      // A tunnelled port can accept a connection that never opens.
      const timeout = setTimeout(() => ws.close(), 5000);

      ws.onopen = () => {
        clearTimeout(timeout);
        if (ws !== socket) return;
        connectionsOpened += 1;
        counters.connectedSinceMs = performance.now();
        counters.reconnects = connectionsOpened - 1;
        connected = true;
        retryAllowed = true;
        resetConnectionState(true);
        viewer.useGui.set({
          websocketState: "connected",
          connectionError: null,
        });
        updateRetryInterval();
        viewer.mutable.current.sendMessage = senderFor(ws);
      };

      ws.onmessage = (event: MessageEvent<ArrayBuffer>) => {
        if (ws !== socket) return;
        const receivedMs = performance.now();
        counters.bytesReceived += event.data.byteLength;
        const messages = decodeHybridMessage(event.data, zstd);
        counters.messagesReceived += messages.length;
        for (const message of messages) {
          // Answers to the statistics pings stop here.
          if (message.type === "ServerPongMessage") {
            counters.roundTripsMs.push(receivedMs - message.sent_ms);
            if (counters.roundTripsMs.length > ROUND_TRIP_WINDOW)
              counters.roundTripsMs.shift();
          } else queue.push(message);
        }
        scheduleDrain();
      };

      ws.onclose = (event) => {
        clearTimeout(timeout);
        if (ws !== socket) return;
        socket = null;
        counters.connectedSinceMs = null;
        // 1002: the server refused this bundle's protocol.
        if (event.code === 1002) {
          console.warn(
            `Connection rejected: ${event.reason}. Client protocol: ${LEIKA_PROTOCOL}`,
          );
          markDisconnected(false, `Connection rejected: ${event.reason}`);
        } else markDisconnected(true, viewer.useGui.get().connectionError);
      };
    }

    const syncPageSubscription = () => {
      const state = viewer.useViewport.get();
      const pageId = state.activePageId;
      if (
        !connected ||
        !state.catalogReady ||
        pageId === null ||
        requestedPageId === pageId
      )
        return;
      requestedPageId = pageId;
      pageGeneration += 1;
      viewer.viewportActions.beginPageSubscription(pageId, pageGeneration);
      viewer.mutable.current.sendMessage({
        type: "PageSubscribeMessage",
        page_id: pageId,
        generation: pageGeneration,
      });
    };
    const unsubscribePageSubscription =
      viewer.useViewport.subscribe(syncPageSubscription);

    // The connection is pinged only while something is watching it. Each
    // tick reports the round trip the previous tick's ping measured.
    const reportStats = () => {
      if (connected) {
        viewer.mutable.current.sendMessage({
          type: "ClientPingMessage",
          sent_ms: performance.now(),
        });
      }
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
        return;
      }
      clearInterval(statsTimer!);
      statsTimer = null;
      counters.roundTripsMs.length = 0;
    };
    const unsubscribeWatchers = connectionStats.store.subscribe(updateWatching);
    updateWatching();

    void zstdReady.then(() => {
      if (!active) return;
      document.addEventListener("visibilitychange", updateRetryInterval);
      updateRetryInterval();
    });
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", updateRetryInterval);
      if (statsTimer !== null) clearInterval(statsTimer);
      unsubscribePageSubscription();
      unsubscribeWatchers();
      const closing = socket;
      socket = null;
      closing?.close();
      connectionStats.forget();
      markDisconnected(false, null);
    };
  }, [server, viewer]);

  return null;
}
