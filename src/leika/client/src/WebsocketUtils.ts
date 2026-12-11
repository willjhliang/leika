import React from "react";

import { randomUuid } from "./utils/randomUuid";
import {
  useViewer,
  type MessageSender,
  type ViewerContextContents,
} from "./ViewerContext";
import type { Message } from "./WebsocketMessages";

export const GUI_MESSAGE_THROTTLE_MS = 50;

/** A throttled sender for this viewer. Its identity is stable, since it goes
 * into effect dependencies and context values, and its timer is cleared on
 * unmount. */
export function useThrottledMessageSender(throttleMilliseconds: number) {
  const viewer = useViewer();
  const sender = React.useMemo(
    () => makeThrottledMessageSender(viewer, throttleMilliseconds),
    [viewer, throttleMilliseconds],
  );
  React.useEffect(() => sender.cancel, [sender]);
  return sender;
}

/** The slot a deferred message waits in: one per control and kind of message,
 * so a newer slider value replaces the last, and per hold frequency, so hold
 * ticks are rate-capped. */
function coalescingKey(message: Message): string {
  const parts: string[] = [message.type];
  if ("uuid" in message) parts.push(message.uuid);
  if (
    message.type === "GuiUpdateMessage" ||
    message.type === "GuiRefreshMessage"
  ) {
    for (const key of Object.keys(message.updates).sort()) parts.push(key);
  } else if (message.type === "GuiButtonHoldMessage") {
    parts.push(String(message.frequency));
  }
  return parts.join(":");
}

/** A value edit that invalidates panes clears them now, before the throttle,
 * and is sent as a refresh whose receipt travels with the last queued value. */
function prepareGuiRefresh(
  viewer: ViewerContextContents,
  message: Message,
): Message {
  if (message.type !== "GuiUpdateMessage" || !("value" in message.updates))
    return message;
  const requestId = randomUuid();
  return viewer.viewportActions.invalidateForInput(message.uuid, requestId)
    ? { ...message, type: "GuiRefreshMessage", request_id: requestId }
    : message;
}

/** Send at most one message per window per coalescing key; the rest wait for
 * the window to close, in the order first filed, so an edit arrives before
 * the submit that commits it. `coalesce: false` gives an event, such as a
 * press, a slot of its own: two presses are two presses. `cancel` drops what
 * waits; the sender stays usable. */
export function makeThrottledMessageSender(
  viewer: ViewerContextContents,
  throttleMilliseconds: number,
) {
  let readyToSend = true;
  let pendingTimer: ReturnType<typeof setTimeout> | null = null;
  // Each message keeps the sender of the connection it was made on, so a
  // reconnect never delivers it to the next one.
  const pending = new Map<
    string | object,
    { message: Message; sendMessage: MessageSender }
  >();

  function openWindow() {
    readyToSend = false;
    pendingTimer = setTimeout(() => {
      pendingTimer = null;
      readyToSend = true;
      if (pending.size === 0) return;
      const queued = [...pending.values()];
      pending.clear();
      for (const { message, sendMessage } of queued) sendMessage(message);
      openWindow();
    }, throttleMilliseconds);
  }

  function send(message: Message, options?: { coalesce?: boolean }) {
    const sendMessage = viewer.mutable.current.sendMessage;
    message = prepareGuiRefresh(viewer, message);
    if (readyToSend) {
      sendMessage(message);
      openWindow();
      return;
    }
    // An object key gives every event its own slot.
    const key = options?.coalesce === false ? {} : coalescingKey(message);
    pending.set(key, { message, sendMessage });
  }

  function cancel() {
    if (pendingTimer !== null) clearTimeout(pendingTimer);
    pendingTimer = null;
    readyToSend = true;
    pending.clear();
  }
  return { send, cancel };
}
