import { describe, expect, it } from "vitest";

import {
  CLIENT_SETTINGS_STORAGE_KEY,
  ClientSettings,
  createClientSettings,
  DEFAULT_CLIENT_SETTINGS,
  MAX_ACCENT_COLOR_CODE_UNITS,
} from "./ClientSettings";
import type { PersistedStorage } from "./utils/persisted";

class MemoryStorage implements PersistedStorage {
  readonly values = new Map<string, string>();
  getItem(key: string): string | null {
    return this.values.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.values.set(key, value);
  }
}

class ThrowingStorage implements PersistedStorage {
  getItem(): string | null {
    throw new Error("storage unavailable");
  }
  setItem(): void {
    throw new Error("storage unavailable");
  }
}

function restored(payload: unknown): ClientSettings {
  const storage = new MemoryStorage();
  storage.values.set(
    CLIENT_SETTINGS_STORAGE_KEY,
    typeof payload === "string" ? payload : JSON.stringify(payload),
  );
  return createClientSettings(storage).get();
}

describe("client settings", () => {
  it("defaults to following the browser with no accent and pane headers shown", () => {
    expect(createClientSettings(new MemoryStorage()).get()).toEqual({
      darkMode: null,
      showPaneTitles: true,
      accentColor: null,
      imageFit: "fit",
      paneStyle: "comfortable",
    });
    expect(createClientSettings(null).get()).toEqual(DEFAULT_CLIENT_SETTINGS);
    expect(createClientSettings(new ThrowingStorage()).get()).toEqual(
      DEFAULT_CLIENT_SETTINGS,
    );
  });

  it("restores a stored payload", () => {
    const settings: ClientSettings = {
      darkMode: true,
      showPaneTitles: false,
      accentColor: "rgb(10, 20, 30)",
      imageFit: "fill",
      paneStyle: "compact",
    };
    expect(restored(settings)).toEqual(settings);
  });

  it("validates each stored field on its own", () => {
    expect(restored({ showPaneTitles: false })).toEqual({
      ...DEFAULT_CLIENT_SETTINGS,
      showPaneTitles: false,
    });
    expect(
      restored({
        darkMode: "yes",
        showPaneTitles: 1,
        accentColor: 7,
        imageFit: "contain",
        paneStyle: "cozy",
      }),
    ).toEqual(DEFAULT_CLIENT_SETTINGS);
    // An accent that no longer parses, or is too long to try, is dropped.
    expect(restored({ darkMode: true, accentColor: "chartreuse-ish" })).toEqual(
      { ...DEFAULT_CLIENT_SETTINGS, darkMode: true },
    );
    expect(
      restored({ accentColor: `#${"0".repeat(MAX_ACCENT_COLOR_CODE_UNITS)}` })
        .accentColor,
    ).toBeNull();
    for (const payload of ["{not json", "null", '"dark"'])
      expect(restored(payload)).toEqual(DEFAULT_CLIENT_SETTINGS);
  });

  it("writes every change back under one key", () => {
    const storage = new MemoryStorage();
    const settings = createClientSettings(storage);
    settings.set({ darkMode: true, accentColor: "rgb(255, 0, 0)" });
    settings.set({ showPaneTitles: false, imageFit: "fill" });
    settings.set({ paneStyle: "compact" });

    expect(storage.values.size).toBe(1);
    expect(
      JSON.parse(storage.values.get(CLIENT_SETTINGS_STORAGE_KEY)!),
    ).toEqual(settings.get());
    expect(createClientSettings(storage).get()).toEqual({
      darkMode: true,
      showPaneTitles: false,
      accentColor: "rgb(255, 0, 0)",
      imageFit: "fill",
      paneStyle: "compact",
    });

    // Auto and the stock accent are stored as choices too.
    settings.set({ darkMode: null, accentColor: null });
    expect(createClientSettings(storage).get().darkMode).toBeNull();
    expect(createClientSettings(storage).get().accentColor).toBeNull();
  });

  it("stays usable when storage is absent or refuses writes", () => {
    for (const storage of [null, new ThrowingStorage()]) {
      const settings = createClientSettings(storage);
      settings.set({ showPaneTitles: false });
      expect(settings.get().showPaneTitles).toBe(false);
    }
  });
});
