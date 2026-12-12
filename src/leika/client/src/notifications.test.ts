import { afterEach, expect, it, vi } from "vitest";
import { toast } from "./components/ui/toast";
import {
  dismissNotification,
  resetNotifications,
  showNotification,
  toastOptionsFor,
  type NotificationProps,
} from "./notifications";

const props = (
  overrides: Partial<NotificationProps> = {},
): NotificationProps => ({
  title: "Export finished",
  body: "Wrote 12 files.",
  loading: false,
  with_close_button: true,
  auto_close_seconds: 5,
  ...overrides,
});

it("renders a timed notification from its server properties", () => {
  expect(toastOptionsFor(props())).toEqual({
    title: "Export finished",
    description: "Wrote 12 files.",
    type: undefined,
    timeout: 5000,
    data: { closeButton: true },
  });
});

it("keeps a loading notification open without an empty description", () => {
  expect(
    toastOptionsFor(
      props({
        body: "",
        loading: true,
        auto_close_seconds: null,
        with_close_button: false,
      }),
    ),
  ).toMatchObject({
    description: undefined,
    type: "loading",
    timeout: 0,
    data: { closeButton: false },
  });
});

afterEach(() => vi.restoreAllMocks());

/** Toasts as the mounted toast provider keeps them: closing one calls its
 * `onClose`. */
function toastList() {
  const open = new Map<string, (() => void) | undefined>();
  const add = vi.spyOn(toast, "add").mockImplementation((options) => {
    open.set(options.id!, options.onClose);
    return options.id!;
  });
  const close = vi.spyOn(toast, "close").mockImplementation((id) => {
    const onClose = open.get(id!);
    open.delete(id!);
    onClose?.();
  });
  return { open, add, close };
}

it("uses the server uuid as the toast id and closes only those on reset", () => {
  const { open, add, close } = toastList();
  showNotification("first", props());
  showNotification("second", props());
  dismissNotification("second");
  expect(add).toHaveBeenCalledWith(expect.objectContaining({ id: "first" }));
  expect(close).toHaveBeenCalledWith("second");

  close.mockClear();
  resetNotifications();
  expect(close.mock.calls.map(([id]) => id)).toEqual(["first"]);
  expect(open.size).toBe(0);
  close.mockClear();
  resetNotifications();
  expect(close).not.toHaveBeenCalled();
});

it("shows again neither a notification the viewer closed nor one that timed out", () => {
  const { open, add } = toastList();
  for (const uuid of ["dismissed", "timed-out", "kept"])
    showNotification(uuid, props());
  // Closed in the tab, as by its close button or its own timer.
  for (const uuid of ["dismissed", "timed-out"]) {
    const onClose = open.get(uuid);
    open.delete(uuid);
    onClose?.();
  }
  // A reconnect replays what Python still shows, and an update reaches only
  // a toast still open.
  resetNotifications();
  add.mockClear();
  for (const uuid of ["dismissed", "timed-out", "kept"])
    showNotification(uuid, props());
  expect(add.mock.calls.map(([options]) => options.id)).toEqual(["kept"]);
});

it("shows again what a reset or Python closed", () => {
  const { add } = toastList();
  showNotification("replayed", props());
  showNotification("removed", props());
  dismissNotification("removed");
  resetNotifications();
  add.mockClear();
  showNotification("replayed", props());
  showNotification("removed", props());
  expect(add.mock.calls.map(([options]) => options.id)).toEqual([
    "replayed",
    "removed",
  ]);
});
