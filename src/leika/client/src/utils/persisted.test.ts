import { describe, expect, it } from "vitest";

import { previewFlag } from "../components/previewFlags";
import { persisted, type PersistedStorage } from "./persisted";

const memory = (entries: [string, string][] = []) => {
  const values = new Map(entries);
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
  };
};
const refusing: PersistedStorage = {
  getItem: () => {
    throw new Error("storage unavailable");
  },
  setItem: () => {
    throw new Error("storage unavailable");
  },
};
const count = (stored: unknown) => (typeof stored === "number" ? stored : 0);

describe("persisted", () => {
  it("restores a value after a reload and notifies readers", () => {
    const storage = memory();
    const before = persisted("count", count, storage);
    let notified = 0;
    before.subscribe(() => (notified += 1));
    before.set(3);
    expect(notified).toBe(1);
    expect(persisted("count", count, storage).get()).toBe(3);
  });

  it("parses malformed or unreadable storage to its default", () => {
    for (const storage of [memory([["count", "{not json"]]), refusing])
      expect(persisted("count", count, storage).get()).toBe(0);
  });

  it("stays usable without writable storage", () => {
    for (const storage of [null, refusing]) {
      const value = persisted("count", count, storage);
      value.set(5);
      expect(value.get()).toBe(5);
    }
  });

  it("keeps only valid preview keys", () => {
    const storage = memory([["flag", JSON.stringify(["notes.md", 4, null])]]);
    expect(previewFlag("flag", storage).get()).toEqual(["notes.md"]);
  });
});
