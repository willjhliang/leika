import * as React from "react";

import { persisted, type PersistedStorage } from "../utils/persisted";

/** A persisted set of the preview keys (a source uuid, pane uuid or filename)
 * that have a flag on, surviving the dialog closing and a reload. */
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

/** Whether this preview fills the window, and its setter. */
export function usePreviewFullscreen(key: string) {
  return usePreviewFlag(fullscreen, key);
}

/** Whether this document shows its contents list (off by default). */
export function usePreviewContents(key: string) {
  return usePreviewFlag(contents, key);
}
