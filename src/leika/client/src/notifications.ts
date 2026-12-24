// Server notifications as toasts. A toast's id is its notification's uuid, so
// showing it again updates it in place, and the ids are kept to close exactly
// these toasts when the connection resets. A reconnect keeps them on screen
// and closes only those its replay does not show again. A toast the tab
// closed itself (its viewer dismissed it or it timed out) stays closed when a
// reconnect or a reload replays it; updates reach only an open toast.

import { toast } from "./components/ui/toast";
import { persisted, tabStorage } from "./utils/persisted";
import type { NotificationShowMessage } from "./WebsocketMessages";

export type NotificationProps = NotificationShowMessage["props"];

const serverToastIds = new Set<string>();
/** Toasts a reconnect kept that its replay has not shown again yet. */
const unreplayed = new Set<string>();

/** The most closed notifications a tab remembers, newest kept. */
const REMEMBERED_CLOSED = 100;

const closedHere = persisted<readonly string[]>(
  "leika.closed-notifications",
  (stored) =>
    Array.isArray(stored)
      ? stored
          .filter((uuid): uuid is string => typeof uuid === "string")
          .slice(-REMEMBERED_CLOSED)
      : [],
  tabStorage(),
);

export function toastOptionsFor(props: NotificationProps) {
  return {
    title: props.title,
    // An empty body would render an empty line under the title.
    description: props.body === "" ? undefined : props.body,
    // "loading" selects the spinner icon.
    type: props.loading ? "loading" : undefined,
    // The toast manager spells "until dismissed" as 0.
    timeout:
      props.auto_close_seconds === null ? 0 : props.auto_close_seconds * 1_000,
    data: { closeButton: props.with_close_button },
  };
}

export function showNotification(uuid: string, props: NotificationProps): void {
  unreplayed.delete(uuid);
  if (closedHere.get().includes(uuid)) return;
  serverToastIds.add(uuid);
  toast.add({
    id: uuid,
    ...toastOptionsFor(props),
    // Python's removals and resets forget the id before closing the toast,
    // so only the tab's own closes are remembered.
    onClose: () => {
      if (serverToastIds.delete(uuid))
        closedHere.set([...closedHere.get(), uuid].slice(-REMEMBERED_CLOSED));
    },
  });
}

export function updateNotification(
  uuid: string,
  props: NotificationProps,
): void {
  toast.update(uuid, toastOptionsFor(props));
}

export function dismissNotification(uuid: string): void {
  serverToastIds.delete(uuid);
  toast.close(uuid);
}

export function resetNotifications(): void {
  unreplayed.clear();
  const uuids = [...serverToastIds];
  serverToastIds.clear();
  for (const uuid of uuids) toast.close(uuid);
}

/** Keep the toasts on screen for the next connection's replay to show again. */
export function retainNotifications(): void {
  for (const uuid of serverToastIds) unreplayed.add(uuid);
}

/** Close the kept toasts the replay did not show again. */
export function completeNotificationReplay(): void {
  for (const uuid of unreplayed) dismissNotification(uuid);
  unreplayed.clear();
}
