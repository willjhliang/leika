import { parseToRgb } from "./components/colorUtils";
import { createStore, type Store } from "./store";
import { persisted, type PersistedStorage } from "./utils/persisted";

/** How an image is sized in its box, as Python's `ImageFit` names it. */
export type ImageFit = "fit" | "fill" | "stretch";

/** The CSS keyword for each fit. The vocabularies disagree on "fill": filling
 * the box is CSS `cover`, and CSS `fill` stretches. */
export const IMAGE_FIT_OBJECT_FIT: Record<
  ImageFit,
  "contain" | "cover" | "fill"
> = {
  fit: "contain",
  fill: "cover",
  stretch: "fill",
};

/** Comfortable panes are separate rounded cards; compact panes share one
 * surface divided by hairlines, with shorter headers. */
export type PaneStyle = "comfortable" | "compact";

/** Display preferences stored in this browser. Python's theme and the
 * Settings popout set the same `darkMode`; the latest change wins. */
export interface ClientSettings {
  /** `null` follows the OS preference. */
  darkMode: boolean | null;
  /** Off, a pane's header overlays its content and shows on hover or focus. */
  showPaneTitles: boolean;
  /** CSS color replacing the theme's accent, or `null` for the stock one. */
  accentColor: string | null;
  /** How image panes size themselves when Python did not say. */
  imageFit: ImageFit;
  paneStyle: PaneStyle;
}

/** One key for every app: these are the browser's preferences. The payload is
 * written whole, defaults included, so a field whose meaning or default
 * changes bumps the version rather than reading an old default as a choice. */
export const CLIENT_SETTINGS_STORAGE_KEY = "leika.settings.v3";
export const MAX_ACCENT_COLOR_CODE_UNITS = 128;

export const DEFAULT_CLIENT_SETTINGS: Readonly<ClientSettings> = {
  darkMode: null,
  showPaneTitles: true,
  accentColor: null,
  // Fitting crops and distorts nothing, the safe default for data.
  imageFit: "fit",
  paneStyle: "comfortable",
};

function oneOf<T>(value: unknown, allowed: readonly T[], fallback: T): T {
  return allowed.includes(value as T) ? (value as T) : fallback;
}

/** Validate a stored payload field by field, so a partial, future or
 * hand-edited entry costs only the fields it broke. */
function parseClientSettings(stored: unknown): ClientSettings {
  const fields =
    typeof stored === "object" && stored !== null
      ? (stored as Record<string, unknown>)
      : {};
  const defaults = DEFAULT_CLIENT_SETTINGS;
  const accent = fields.accentColor;
  return {
    darkMode: oneOf(fields.darkMode, [true, false], defaults.darkMode),
    showPaneTitles: oneOf(
      fields.showPaneTitles,
      [true, false],
      defaults.showPaneTitles,
    ),
    // An accent that no longer parses would blank out every control that
    // reads `--primary`.
    accentColor:
      typeof accent === "string" &&
      accent.length <= MAX_ACCENT_COLOR_CODE_UNITS &&
      parseToRgb(accent) !== null
        ? accent
        : defaults.accentColor,
    imageFit: oneOf(
      fields.imageFit,
      ["fit", "fill", "stretch"],
      defaults.imageFit,
    ),
    paneStyle: oneOf(
      fields.paneStyle,
      ["comfortable", "compact"],
      defaults.paneStyle,
    ),
  };
}

/** The browser's settings, restored from storage; every change is stored. */
export function createClientSettings(
  storage?: PersistedStorage | null,
): Store<ClientSettings> {
  const saved = persisted(
    CLIENT_SETTINGS_STORAGE_KEY,
    parseClientSettings,
    storage,
  );
  const store = createStore(saved.get());
  store.subscribe(() => saved.set(store.get()));
  return store;
}
