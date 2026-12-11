import { describe, expect, it } from "vitest";

import { commandHotkey, hotkeyMatches } from "./commandHotkeys";

const event = (
  overrides: Partial<{
    key: string;
    ctrlKey: boolean;
    metaKey: boolean;
    shiftKey: boolean;
    altKey: boolean;
  }> = {},
) => ({
  key: "k",
  ctrlKey: false,
  metaKey: false,
  shiftKey: false,
  altKey: false,
  ...overrides,
});

describe("hotkeyMatches", () => {
  it("accepts either platform modifier for mod shortcuts", () => {
    expect(hotkeyMatches(event({ ctrlKey: true }), "mod+k")).toBe(true);
    expect(hotkeyMatches(event({ metaKey: true }), "mod+k")).toBe(true);
    expect(hotkeyMatches(event(), "mod+k")).toBe(false);
  });

  it("requires the exact non-modifier key set", () => {
    expect(hotkeyMatches(event({ key: "x", shiftKey: true }), "shift+x")).toBe(
      true,
    );
    expect(
      hotkeyMatches(
        event({ key: "x", shiftKey: true, altKey: true }),
        "shift+x",
      ),
    ).toBe(false);
    expect(
      hotkeyMatches(
        event({ key: "x", shiftKey: true, ctrlKey: true }),
        "shift+x",
      ),
    ).toBe(false);
  });

  it("reads a command's Cmd/Ctrl hotkey as either modifier", () => {
    const definition = commandHotkey("R", "cmd/ctrl+shift");
    expect(definition).toBe("mod+shift+R");
    expect(
      hotkeyMatches(
        event({ key: "R", metaKey: true, shiftKey: true }),
        definition,
      ),
    ).toBe(true);
    expect(commandHotkey("escape", null)).toBe("escape");
  });

  it("names the space bar the way Python's hotkeys do", () => {
    expect(hotkeyMatches(event({ key: " " }), "space")).toBe(true);
    expect(hotkeyMatches(event({ key: " ", altKey: true }), "alt+space")).toBe(
      true,
    );
  });
});
