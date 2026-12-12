import React from "react";

import { randomUuid } from "./utils/randomUuid";
import {
  useViewer,
  type MessageSender,
  type ViewerContextContents,
} from "./ViewerContext";
import type { Message } from "./WebsocketMessages";

/** How often one control may report to Python. */
export const GUI_MESSAGE_THROTTLE_MS = 50;

/** A throttled sender for this viewer. Its identity is stable, since it goes
 * into effect dependencies and context values, and it sends what waits on
 * unmount. */
export function useThrottledMessageSender() {
  const viewer = useViewer();
  const sender = React.useMemo(
    () => makeThrottledMessageSender(viewer),
    [viewer],
  );
  React.useEffect(() => sender.flush, [sender]);
  return sender;
}

/** The slot a deferred message waits in: one per control and kind of message,
 * so a newer slider value replaces the last, and per hold frequency, so hold
 * ticks are rate-capped. */
function coalescingKey(message: Message): string {
  let key = `${message.type}:${"uuid" in message ? message.uuid : ""}`;
  if (
    message.type === "GuiUpdateMessage" ||
    message.type === "GuiRefreshMessage"
  )
    // Joined rather than spread: an update may carry very many fields.
    key += `:${Object.keys(message.updates).sort().join(":")}`;
  else if (message.type === "GuiButtonHoldMessage")
    key += `:${message.frequency}`;
  return key;
}

/** Send at most one message per window per coalescing key; the rest wait for
 * the window to close, in the order first filed, so an edit arrives before
 * the submit that commits it. `coalesce: false` gives an event, such as a
 * press, a slot of its own: two presses are two presses. `flush` sends what
 * waits now; the sender stays usable. */
export function makeThrottledMessageSender(viewer: ViewerContextContents) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  // Each message keeps the sender of the connection it was made on, so a
  // reconnect never delivers it to the next one.
  const pending = new Map<string | object, [Message, MessageSender]>();

  const sendPending = () => {
    const queued = [...pending.values()];
    pending.clear();
    for (const [message, sendMessage] of queued) sendMessage(message);
  };
  const openWindow = () => {
    timer = setTimeout(() => {
      timer = undefined;
      if (pending.size === 0) return;
      sendPending();
      openWindow();
    }, GUI_MESSAGE_THROTTLE_MS);
  };

  function send(message: Message, options?: { coalesce?: boolean }) {
    const sendMessage = viewer.mutable.current.sendMessage;
    // A value edit that invalidates panes clears them now, before the
    // throttle, and is sent as a refresh whose receipt travels with the last
    // queued value.
    if (message.type === "GuiUpdateMessage" && "value" in message.updates) {
      const requestId = randomUuid();
      if (viewer.viewportActions.invalidateForInput(message.uuid, requestId))
        message = {
          ...message,
          type: "GuiRefreshMessage",
          request_id: requestId,
        };
    }
    if (timer === undefined) {
      sendMessage(message);
      openWindow();
    } else {
      // An object key gives every event its own slot.
      const key = options?.coalesce === false ? {} : coalescingKey(message);
      pending.set(key, [message, sendMessage]);
    }
  }

  function flush() {
    clearTimeout(timer);
    timer = undefined;
    sendPending();
  }
  return { send, flush };
}
