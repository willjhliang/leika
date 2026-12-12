import { parseColor } from "./components/colorUtils";
import { createStore, type Store } from "./store";
import { persisted, type PersistedStorage } from "./utils/persisted";

/** Each setting's choices, its default first. */
const CHOICES = {
  /** `null` follows the OS preference. */
  darkMode: [null, true, false],
  /** Off, a pane's header overlays its content and shows on hover or keyboard
   * focus; on, it is a row above the content. */
  showPaneTitles: [false, true],
  /** How image panes size themselves when Python did not say. Fitting crops
   * and distorts nothing, the safe default for data. */
  imageFit: ["fit", "fill", "stretch"],
  /** Comfortable panes are separate rounded cards; compact panes share one
   * surface divided by hairlines, with shorter headers. */
  paneStyle: ["comfortable", "compact"],
} as const;
type Choices = typeof CHOICES;

/** How an image is sized in its box, as Python's `ImageFit` names it. */
export type ImageFit = Choices["imageFit"][number];
export type PaneStyle = Choices["paneStyle"][number];

/** Display preferences stored in this browser. Python's theme and the
 * Settings popout set the same `darkMode`; the latest change wins. */
export type ClientSettings = {
  -readonly [K in keyof Choices]: Choices[K][number];
} & {
  /** CSS color replacing the theme's accent, or `null` for the stock one. */
  accentColor: string | null;
};

/** The CSS keyword for each fit. The vocabularies disagree on "fill": filling
 * the box is CSS `cover`, and CSS `fill` stretches. */
export const IMAGE_FIT_OBJECT_FIT = {
  fit: "contain",
  fill: "cover",
  stretch: "fill",
} as const satisfies Record<ImageFit, string>;

/** One key for every app: these are the browser's preferences. The payload is
 * written whole, defaults included, so a field whose meaning or default
 * changes bumps the version rather than reading an old default as a choice. */
export const CLIENT_SETTINGS_STORAGE_KEY = "leika.settings.v4";
export const MAX_ACCENT_COLOR_CODE_UNITS = 128;

/** Validate a stored payload field by field, so a partial, future or
 * hand-edited entry costs only the fields it broke. */
function parseClientSettings(stored: unknown): ClientSettings {
  const fields: Record<string, unknown> = Object(stored);
  const { accentColor: accent } = fields;
  const choices = Object.entries(CHOICES).map(([key, options]) => {
    const value = fields[key];
    return [
      key,
      (options as readonly unknown[]).includes(value) ? value : options[0],
    ];
  });
  return {
    ...(Object.fromEntries(choices) as Omit<ClientSettings, "accentColor">),
    // An accent that no longer parses would blank out every control that
    // reads `--primary`. Only the opaque `rgb()` or 3/6-digit hex the accent
    // picker writes is kept.
    accentColor:
      typeof accent === "string" &&
      accent.length <= MAX_ACCENT_COLOR_CODE_UNITS &&
      /^(?:rgb\(|#(?:[\da-f]{3}|[\da-f]{6})$)/i.test(accent.trim()) &&
      parseColor(accent) !== null
        ? accent
        : null,
  };
}

export const DEFAULT_CLIENT_SETTINGS: Readonly<ClientSettings> =
  parseClientSettings(undefined);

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
