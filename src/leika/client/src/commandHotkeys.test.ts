import { describe, expect, it } from "vitest";

import {
  activatesControl,
  commandHotkey,
  hotkeyMatches,
} from "./commandHotkeys";

type Modifiers = "ctrl" | "meta" | "shift" | "alt";
const press = (key: string, ...modifiers: Modifiers[]) => ({
  key,
  ctrlKey: modifiers.includes("ctrl"),
  metaKey: modifiers.includes("meta"),
  shiftKey: modifiers.includes("shift"),
  altKey: modifiers.includes("alt"),
});

describe("hotkeyMatches", () => {
  it.each([
    // `mod` is either platform modifier.
    [press("k", "ctrl"), "mod+k", true],
    [press("k", "meta"), "mod+k", true],
    [press("k"), "mod+k", false],
    // Every other modifier must match exactly.
    [press("x", "shift"), "shift+x", true],
    [press("x", "shift", "alt"), "shift+x", false],
    [press("x", "shift", "ctrl"), "shift+x", false],
    // The space bar, named the way Python's hotkeys do.
    [press(" "), "space", true],
    [press(" ", "alt"), "alt+space", true],
  ])("matches %o against %s: %s", (event, definition, matches) => {
    expect(hotkeyMatches(event, definition)).toBe(matches);
  });

  it("reads a command's Cmd/Ctrl hotkey as either modifier", () => {
    const definition = commandHotkey("R", "cmd/ctrl+shift");
    expect(definition).toBe("mod+shift+R");
    expect(hotkeyMatches(press("R", "meta", "shift"), definition)).toBe(true);
    expect(commandHotkey("escape", null)).toBe("escape");
  });
});

describe("activatesControl", () => {
  const element = (tagName: string, role: string | null = null) => ({
    tagName,
    getAttribute: () => role,
  });

  it.each([
    element("BUTTON"),
    element("A"),
    element("SUMMARY"),
    element("SPAN", "checkbox"),
    element("BUTTON", "switch"),
    element("DIV", "tab"),
    element("DIV", "option"),
    element("DIV", "menuitem"),
  ])("leaves Space and Enter to a focused %o", (target) => {
    expect(activatesControl(press(" "), target)).toBe(true);
    expect(activatesControl(press("Enter"), target)).toBe(true);
  });

  it("lets other keys, modified keys and other targets through", () => {
    expect(activatesControl(press("k"), element("BUTTON"))).toBe(false);
    expect(activatesControl(press(" ", "shift"), element("BUTTON"))).toBe(
      false,
    );
    expect(activatesControl(press(" "), element("DIV"))).toBe(false);
    expect(activatesControl(press(" "), null)).toBe(false);
  });
});
