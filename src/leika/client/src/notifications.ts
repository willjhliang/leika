// Server notifications as toasts. A toast's id is its notification's uuid, so
// showing it again updates it in place, and the ids are kept to close exactly
// these toasts when the connection resets.

import { toast } from "./components/ui/toast";
import type { NotificationShowMessage } from "./WebsocketMessages";

export type NotificationProps = NotificationShowMessage["props"];

const serverToastIds = new Set<string>();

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
  serverToastIds.add(uuid);
  toast.add({
    id: uuid,
    ...toastOptionsFor(props),
    onRemove: () => serverToastIds.delete(uuid),
  });
}

export function updateNotification(
  uuid: string,
  props: NotificationProps,
): void {
  toast.update(uuid, toastOptionsFor(props));
}

export function dismissNotification(uuid: string): void {
  toast.close(uuid);
}

export function resetNotifications(): void {
  for (const uuid of serverToastIds) toast.close(uuid);
  serverToastIds.clear();
}
