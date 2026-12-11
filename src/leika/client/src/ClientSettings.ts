import React from "react";

import { parseToRgb } from "./components/colorUtils";
import { Store, createStore } from "./store";

/** How an image is sized inside the box it is given, named the way this
 * control usually is. Kept in step with `ImageFit` on the Python side, which
 * is what arrives on a pane's `fit`. */
export type ImageFit = "fit" | "fill" | "stretch";

/** The CSS keyword each one applies. The two vocabularies disagree on "fill":
 * CSS means stretching by it, so filling the box is CSS `cover`. */
export const IMAGE_FIT_OBJECT_FIT: Record<
  ImageFit,
  "contain" | "cover" | "fill"
> = {
  fit: "contain",
  fill: "cover",
  stretch: "fill",
};

const IMAGE_FITS = Object.keys(IMAGE_FIT_OBJECT_FIT) as ImageFit[];

/** Rex's pane styles. Comfortable panes are separate rounded cards with a
 * strip of window chrome between them; compact panes share one surface,
 * divided by hairlines, with shorter headers, so the data gets the room. */
export type PaneStyle = "comfortable" | "compact";

const PANE_STYLES: readonly PaneStyle[] = ["comfortable", "compact"];

/** Display preferences stored in the browser. Python's theme setter and
 * the Settings GUI update the same selection; the latest change takes effect. */
export interface ClientSettings {
  /** `null` is Auto and follows the browser's OS preference. */
  darkMode: boolean | null;
  /** Give every pane a header row above its content. Off, the header
   * overlays the content and appears only on hover or focus. */
  showPaneTitles: boolean;
  /** CSS color replacing the theme's near-black accent, or `null` for stock. */
  accentColor: string | null;
  /** How image panes size themselves when Python did not say. */
  imageFit: ImageFit;
  paneStyle: PaneStyle;
}

export interface ClientSettingsActions {
  /** Select Auto (`null`), Light (`false`), or Dark (`true`). Both the GUI
   * and incoming theme configuration messages use this setter. */
  setDarkMode: (darkMode: boolean | null) => void;
  setShowPaneTitles: (showPaneTitles: boolean) => void;
  setAccentColor: (accentColor: string | null) => void;
  setImageFit: (imageFit: ImageFit) => void;
  setPaneStyle: (paneStyle: PaneStyle) => void;
}

export interface ClientSettingsStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** Unlike the control panel's layout, these say nothing about one app, so the
 * key carries neither the server URL nor the workspace: one browser, one set of
 * preferences.
 *
 * A payload is written whole, defaults included, so a stored value cannot tell
 * a choice from the default of its day. When a field's meaning or default
 * changes, the version goes up and the old key is retired whole rather than
 * migrated: these preferences are cheap to set again, and a stale default must
 * not pass for a choice. */
export const CLIENT_SETTINGS_STORAGE_KEY = "leika.settings.v3";
export const MAX_CLIENT_SETTINGS_JSON_CODE_UNITS = 4_096;
export const MAX_ACCENT_COLOR_CODE_UNITS = 128;

export function defaultClientSettings(): ClientSettings {
  // Fitting shows the whole image, which is the safe default for data: it
  // crops nothing and distorts nothing.
  return {
    darkMode: null,
    showPaneTitles: true,
    accentColor: null,
    imageFit: "fit",
    paneStyle: "comfortable",
  };
}

function browserStorage(): ClientSettingsStorage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** Read stored preferences, falling back to the default for any field the
 * payload does not carry as the right type. Validating field by field means a
 * partial write, a payload from a future version, or a hand-edited entry costs
 * only the fields it actually broke. */
export function readClientSettings(
  storage: ClientSettingsStorage | null,
): ClientSettings {
  const defaults = defaultClientSettings();
  if (storage === null) return defaults;

  let parsed: unknown;
  try {
    const raw = storage.getItem(CLIENT_SETTINGS_STORAGE_KEY);
    if (raw === null) return defaults;
    if (raw.length > MAX_CLIENT_SETTINGS_JSON_CODE_UNITS) return defaults;
    parsed = JSON.parse(raw);
  } catch {
    return defaults;
  }
  if (typeof parsed !== "object" || parsed === null) return defaults;

  const stored = parsed as Record<string, unknown>;
  return {
    darkMode:
      typeof stored.darkMode === "boolean"
        ? stored.darkMode
        : defaults.darkMode,
    showPaneTitles:
      typeof stored.showPaneTitles === "boolean"
        ? stored.showPaneTitles
        : defaults.showPaneTitles,
    // An accent that no longer parses would be written into `--primary` as-is
    // and blank out every control that uses it, so it is dropped here.
    accentColor:
      typeof stored.accentColor === "string" &&
      stored.accentColor.length <= MAX_ACCENT_COLOR_CODE_UNITS &&
      parseToRgb(stored.accentColor) !== null
        ? stored.accentColor
        : defaults.accentColor,
    imageFit: IMAGE_FITS.includes(stored.imageFit as ImageFit)
      ? (stored.imageFit as ImageFit)
      : defaults.imageFit,
    paneStyle: PANE_STYLES.includes(stored.paneStyle as PaneStyle)
      ? (stored.paneStyle as PaneStyle)
      : defaults.paneStyle,
  };
}

/** Browser-owned display preferences, restored from storage on mount. */
export function useClientSettings(
  storage: ClientSettingsStorage | null = browserStorage(),
): {
  store: Store<ClientSettings>;
  actions: ClientSettingsActions;
} {
  const store = React.useMemo(
    () => createStore(readClientSettings(storage)),
    [storage],
  );

  const actions = React.useMemo<ClientSettingsActions>(() => {
    const update = (settings: Partial<ClientSettings>): void => {
      store.set(settings);
      if (storage === null) return;
      try {
        storage.setItem(
          CLIENT_SETTINGS_STORAGE_KEY,
          JSON.stringify(store.get()),
        );
      } catch {
        // Storage can be unavailable or full. Preferences remain usable for
        // the rest of the session.
      }
    };
    return {
      setDarkMode: (darkMode) => update({ darkMode }),
      setShowPaneTitles: (showPaneTitles) => update({ showPaneTitles }),
      setAccentColor: (accentColor) => update({ accentColor }),
      setImageFit: (imageFit) => update({ imageFit }),
      setPaneStyle: (paneStyle) => update({ paneStyle }),
    };
  }, [storage, store]);

  return { store, actions };
}
