// Toggles a preview remembers per previewed thing (full-window, contents
// list), kept in browser storage so they survive the dialog closing and a
// page reload. Only keys that are on are stored.

import * as React from "react";

import { persisted, type PersistedStorage } from "../utils/persisted";

/** Open a persistent set of preview keys that have a flag on. */
export function previewFlag(
  storageKey: string,
  storage?: PersistedStorage | null,
) {
  return persisted(
    storageKey,
    (stored): readonly string[] =>
      Array.isArray(stored)
        ? stored.filter((key): key is string => typeof key === "string")
        : [],
    storage,
  );
}

const fullscreen = previewFlag("leika.preview-fullscreen.v1");
const contents = previewFlag("leika.preview-contents.v1");

/** Whether the preview `key` names has `flag` on, and its setter. `key` is a
 * source uuid, a pane uuid, or a filename for a one-off file. */
function usePreviewFlag(
  flag: ReturnType<typeof previewFlag>,
  key: string,
): [boolean, (next: boolean) => void] {
  const isOn = () => flag.get().includes(key);
  const value = React.useSyncExternalStore(flag.subscribe, isOn, isOn);
  const set = React.useCallback(
    (next: boolean) => {
      const keys = flag.get();
      if (next === keys.includes(key)) return;
      flag.set(next ? [...keys, key] : keys.filter((other) => other !== key));
    },
    [flag, key],
  );
  return [value, set];
}

/** Whether this preview fills the window. */
export function usePreviewFullscreen(key: string) {
  return usePreviewFlag(fullscreen, key);
}

/** Whether this document shows its contents list. Off by default. */
export function usePreviewContents(key: string) {
  return usePreviewFlag(contents, key);
}
