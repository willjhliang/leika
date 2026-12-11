import { describe, expect, it } from "vitest";

import {
  activatesControl,
  commandHotkey,
  hotkeyMatches,
} from "./commandHotkeys";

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

describe("activatesControl", () => {
  const element = (tagName: string, role: string | null = null) => ({
    tagName,
    getAttribute: () => role,
  });

  it("leaves Space and Enter to the focused control they activate", () => {
    for (const target of [
      element("BUTTON"),
      element("A"),
      element("SUMMARY"),
      element("SPAN", "checkbox"),
      element("BUTTON", "switch"),
      element("DIV", "tab"),
      element("DIV", "option"),
      element("DIV", "menuitem"),
    ]) {
      expect(activatesControl(event({ key: " " }), target)).toBe(true);
      expect(activatesControl(event({ key: "Enter" }), target)).toBe(true);
    }
  });

  it("lets other keys, modified keys and other targets through", () => {
    expect(activatesControl(event({ key: "k" }), element("BUTTON"))).toBe(
      false,
    );
    expect(
      activatesControl(event({ key: " ", shiftKey: true }), element("BUTTON")),
    ).toBe(false);
    expect(activatesControl(event({ key: " " }), element("DIV"))).toBe(false);
    expect(activatesControl(event({ key: " " }), null)).toBe(false);
  });
});
