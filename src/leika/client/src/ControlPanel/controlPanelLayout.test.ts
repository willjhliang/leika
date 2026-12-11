import { describe, expect, it } from "vitest";

import {
  createControlPanelSession,
  parseControlPanelLayout,
} from "./controlPanelLayout";

class MemoryStorage {
  values = new Map<string, string>();
  getItem = (key: string) => this.values.get(key) ?? null;
  setItem = (key: string, value: string) => void this.values.set(key, value);
}

const KEY = "leika.control-panel:ws://one:lab";

describe("control panel session", () => {
  it("follows the theme, starting docked left, until the viewer arranges it", () => {
    const session = createControlPanelSession(new MemoryStorage());
    expect(session.store.get().placement).toBe("left");
    session.sync("ws://one", "lab", "right");
    expect(session.store.get()).toMatchObject({
      placement: "right",
      width: 320,
      collapsed: false,
    });
    session.sync("ws://one", "lab", "floating");
    expect(session.store.get().placement).toBe("floating");

    session.save({ placement: "floating", right: 40, top: 60 });
    session.sync("ws://one", "lab", "right");
    expect(session.store.get()).toMatchObject({ right: 40, top: 60 });
    expect(session.store.get().placement).toBe("floating");
  });

  it("remembers one arrangement per server and workspace, and forgets it on reset", () => {
    const storage = new MemoryStorage();
    const first = createControlPanelSession(storage);
    first.sync("ws://one", "lab", "floating");
    first.preview({ width: 500 });
    expect(storage.values.size).toBe(0);
    first.save({ placement: "left", collapsed: true });

    const reloaded = () => {
      const session = createControlPanelSession(storage);
      session.sync("ws://one", "lab", "right");
      return session;
    };
    expect(reloaded().store.get()).toEqual({
      placement: "left",
      right: 15,
      top: 15,
      width: 500,
      collapsed: true,
    });
    const other = createControlPanelSession(storage);
    other.sync("ws://one", "other", "right");
    expect(other.store.get().placement).toBe("right");

    const session = reloaded();
    session.reset();
    expect(session.store.get()).toMatchObject({
      placement: "right",
      width: 320,
      collapsed: false,
    });
    expect(reloaded().store.get().placement).toBe("right");
    session.sync("ws://one", "lab", "floating");
    expect(session.store.get().placement).toBe("floating");
  });

  it("keeps the panel in place, and saves nothing, while the workspace is unknown", () => {
    const storage = new MemoryStorage();
    const session = createControlPanelSession(storage);
    session.sync("ws://one", "lab", "floating");
    session.save({ placement: "right" });
    session.sync("ws://one", null, "floating");
    expect(session.store.get().placement).toBe("right");
    session.save({ collapsed: true });
    expect(JSON.parse(storage.values.get(KEY)!).collapsed).toBe(false);
  });

  it("works without storage", () => {
    const session = createControlPanelSession(null);
    session.sync("ws://one", "lab", "right");
    session.save({ collapsed: true });
    expect(session.store.get().collapsed).toBe(true);
  });
});

describe("parseControlPanelLayout", () => {
  const layout = { placement: "left", right: 0, top: 0, width: 320 };

  it.each([
    undefined,
    null,
    "left",
    { ...layout, placement: "top", collapsed: false },
    { ...layout, right: "0", collapsed: false },
    { ...layout, width: Infinity, collapsed: false },
    layout,
  ])("ignores %o, which is not a saved arrangement", (stored) => {
    expect(parseControlPanelLayout(stored)).toBeNull();
  });

  it("clamps a saved width to the resizable range", () => {
    const wide = { ...layout, width: 5_000, collapsed: false };
    expect(parseControlPanelLayout(wide)?.width).toBe(600);
  });
});
