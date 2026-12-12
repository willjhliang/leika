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
  const element = (
    tagName: string,
    attributes: Record<string, string> = {},
  ) => ({ tagName, getAttribute: (name: string) => attributes[name] ?? null });

  it.each([
    element("BUTTON"),
    element("A"),
    element("SUMMARY"),
    element("SPAN", { role: "checkbox" }),
    element("BUTTON", { role: "switch" }),
    element("DIV", { role: "tab" }),
    element("DIV", { role: "option" }),
    element("DIV", { role: "menuitem" }),
    element("INPUT", { type: "checkbox" }),
    element("INPUT", { type: "radio" }),
    element("INPUT", { type: "color" }),
  ])("leaves Space and Enter to a focused %o", (target) => {
    expect(activatesControl(press(" "), target)).toBe(true);
    expect(activatesControl(press("Enter"), target)).toBe(true);
  });

  it("leaves arrows to a native radio, which moves its choice", () => {
    const radio = element("INPUT", { type: "radio" });
    expect(activatesControl(press("ArrowDown"), radio)).toBe(true);
    expect(activatesControl(press("ArrowDown"), element("BUTTON"))).toBe(false);
  });

  it("lets other keys, modified keys and other targets through", () => {
    expect(activatesControl(press("k"), element("BUTTON"))).toBe(false);
    expect(activatesControl(press(" ", "shift"), element("BUTTON"))).toBe(
      false,
    );
    expect(activatesControl(press(" "), element("DIV"))).toBe(false);
    expect(
      activatesControl(press(" "), element("INPUT", { type: "range" })),
    ).toBe(false);
    expect(activatesControl(press(" "), null)).toBe(false);
  });
});
