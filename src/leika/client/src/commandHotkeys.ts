import { useEffect, useRef } from "react";

import { createStore } from "./store";
import { isFormElement } from "./utils/isFormElement";
import type { RegisterCommandMessage } from "./WebsocketMessages";

type CommandProps = RegisterCommandMessage["props"];
export type HotkeyKey = NonNullable<CommandProps["hotkey"]>;
export type KeyModifier = CommandProps["modifier"];
export type HotkeyBinding = [definition: string, handler: () => void];

type HotkeyEvent = Pick<
  KeyboardEvent,
  "key" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey"
>;

const paletteStore = createStore({ open: false });

/** The command palette's open state, for the chrome that opens it. */
export const commandPalette = {
  open: () => paletteStore.set({ open: true }),
  close: () => paletteStore.set({ open: false }),
  useOpen: () => paletteStore((state) => state.open),
};

/** A command's hotkey as a definition `hotkeyMatches` reads, such as
 * "mod+shift+r". */
export const commandHotkey = (key: HotkeyKey, modifier: KeyModifier) =>
  modifier === null ? key : `${modifier.replace("cmd/ctrl", "mod")}+${key}`;

/** Whether a key event presses a "+"-joined definition. `mod` is Ctrl or
 * Cmd, either one; every other modifier must match exactly. */
export function hotkeyMatches(event: HotkeyEvent, definition: string): boolean {
  const parts = definition.toLowerCase().split("+");
  // The space bar's `key` is " ", which a "+"-joined definition names "space".
  const key = event.key === " " ? "space" : event.key.toLowerCase();
  return (
    key === parts.at(-1) &&
    (parts.includes("mod")
      ? event.ctrlKey || event.metaKey
      : !event.ctrlKey && !event.metaKey) &&
    event.shiftKey === parts.includes("shift") &&
    event.altKey === parts.includes("alt")
  );
}

/** Elements, by tag, role or input type, that a plain Space or Enter
 * activates. Text fields are left out: hotkeys skip them for every key. */
const ACTIVATED = new Set([
  "A",
  "BUTTON",
  "SUMMARY",
  "button",
  "checkbox",
  "color",
  "file",
  "image",
  "link",
  "menuitem",
  "menuitemcheckbox",
  "menuitemradio",
  "option",
  "radio",
  "reset",
  "submit",
  "switch",
  "tab",
]);

/** Whether an unmodified key press is one a focused control takes, where a
 * hotkey must not take it from the control: Space or Enter on a control
 * they activate, or an arrow on a native radio, which moves its choice.
 * Sliders and Base UI's composites handle their own arrows before any hotkey
 * sees them. */
export function activatesControl(
  event: HotkeyEvent,
  target: Pick<Element, "tagName" | "getAttribute"> | null,
): boolean {
  if (
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    event.altKey ||
    typeof target?.getAttribute !== "function"
  )
    return false;
  const type = target.tagName === "INPUT" ? target.getAttribute("type") : null;
  if (event.key.startsWith("Arrow")) return type === "radio";
  return (
    (event.key === " " || event.key === "Enter") &&
    [target.tagName, target.getAttribute("role"), type].some((name) =>
      ACTIVATED.has(name ?? ""),
    )
  );
}

/** Bind window-level hotkeys, ignoring keystrokes typed into form fields,
 * Space or Enter on a control they activate, and keys something else (a
 * popup, a drag, pane zoom) has already handled. */
export function useHotkeys(hotkeys: readonly HotkeyBinding[]): void {
  const handlers = useRef(hotkeys);
  handlers.current = hotkeys;
  const enabled = hotkeys.length > 0;
  useEffect(() => {
    if (!enabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as Element | null;
      if (
        event.defaultPrevented ||
        isFormElement(target) ||
        activatesControl(event, target)
      )
        return;
      const match = handlers.current.find(([definition]) =>
        hotkeyMatches(event, definition),
      );
      if (match === undefined) return;
      event.preventDefault();
      match[1]();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled]);
}
