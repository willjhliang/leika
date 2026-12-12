import { describe, expect, it } from "vitest";

import {
  CLIENT_SETTINGS_STORAGE_KEY as KEY,
  type ClientSettings,
  createClientSettings,
  DEFAULT_CLIENT_SETTINGS as DEFAULTS,
  MAX_ACCENT_COLOR_CODE_UNITS,
} from "./ClientSettings";
import type { PersistedStorage } from "./utils/persisted";

const memory = (values = new Map<string, string>()) => ({
  values,
  getItem: (key: string) => values.get(key) ?? null,
  setItem: (key: string, value: string) => void values.set(key, value),
});

const refusing: PersistedStorage = {
  getItem: () => {
    throw new Error("storage unavailable");
  },
  setItem: () => {
    throw new Error("storage unavailable");
  },
};

const restored = (payload: unknown) =>
  createClientSettings(
    memory(
      new Map([
        [KEY, typeof payload === "string" ? payload : JSON.stringify(payload)],
      ]),
    ),
  ).get();

const custom: ClientSettings = {
  darkMode: true,
  showPaneTitles: true,
  accentColor: "rgb(10, 20, 30)",
  contentFit: "fill",
  paneStyle: "compact",
};

describe("client settings", () => {
  it("defaults to following the browser with no accent and pane headers on hover", () => {
    expect(DEFAULTS).toEqual({
      darkMode: null,
      showPaneTitles: false,
      accentColor: null,
      contentFit: "fit",
      paneStyle: "comfortable",
    });
    for (const storage of [memory(), null, refusing])
      expect(createClientSettings(storage).get()).toEqual(DEFAULTS);
  });

  it.each([
    ["a whole payload", custom, custom],
    ["one field", { showPaneTitles: true }, { showPaneTitles: true }],
    [
      "invalid fields",
      {
        darkMode: "yes",
        showPaneTitles: 1,
        accentColor: 7,
        contentFit: "contain",
        paneStyle: "cozy",
      },
      {},
    ],
    // An accent that no longer parses, or is too long to try, is dropped.
    ["an unparsable accent", { accentColor: "chartreuse-ish" }, {}],
    // Only the opaque colors the accent picker writes are kept.
    ["a 3-digit hex accent", { accentColor: "#AbC" }, { accentColor: "#AbC" }],
    ["an rgba() accent", { accentColor: "rgba(10, 20, 30, 1)" }, {}],
    ["a 4-digit hex accent", { accentColor: "#abcd" }, {}],
    ["an 8-digit hex accent", { accentColor: "#aabbccdd" }, {}],
    [
      "an overlong accent",
      { accentColor: `#${"0".repeat(MAX_ACCENT_COLOR_CODE_UNITS)}` },
      {},
    ],
    ["malformed JSON", "{not json", {}],
    ["null", "null", {}],
    ["a string", '"dark"', {}],
  ])("restores %s field by field", (_, payload, expected) => {
    expect(restored(payload)).toEqual({ ...DEFAULTS, ...expected });
  });

  it("writes every change back under one key", () => {
    const storage = memory();
    const settings = createClientSettings(storage);
    settings.set({ darkMode: true, accentColor: "rgb(10, 20, 30)" });
    settings.set({ showPaneTitles: true, contentFit: "fill" });
    settings.set({ paneStyle: "compact" });
    expect([...storage.values.keys()]).toEqual([KEY]);
    expect(createClientSettings(storage).get()).toEqual(custom);

    // Auto and the stock accent are stored as choices too.
    settings.set({ darkMode: null, accentColor: null });
    expect(createClientSettings(storage).get()).toMatchObject({
      darkMode: null,
      accentColor: null,
    });
  });

  it("stays usable when storage is absent or refuses writes", () => {
    for (const storage of [null, refusing]) {
      const settings = createClientSettings(storage);
      settings.set({ showPaneTitles: true });
      expect(settings.get().showPaneTitles).toBe(true);
    }
  });
});
