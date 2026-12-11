import type { RegisterCommandMessage } from "./WebsocketMessages";

type CommandProps = RegisterCommandMessage["props"];
export type HotkeyKey = NonNullable<CommandProps["hotkey"]>;
export type KeyModifier = CommandProps["modifier"];
export type HotkeyBinding = [definition: string, handler: () => void];

type HotkeyEvent = Pick<
  KeyboardEvent,
  "key" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey"
>;

/** A command's hotkey as a definition `hotkeyMatches` reads, such as
 * "mod+shift+r". */
export function commandHotkey(key: HotkeyKey, modifier: KeyModifier): string {
  return modifier === null
    ? key
    : `${modifier.replace("cmd/ctrl", "mod")}+${key}`;
}

/** Whether a key event presses a "+"-joined definition. `mod` is Ctrl or
 * Cmd, either one; every other modifier must match exactly. */
export function hotkeyMatches(event: HotkeyEvent, definition: string): boolean {
  const parts = definition.toLowerCase().split("+");
  const mod = parts.includes("mod");
  // The space bar's `key` is " ", which a "+"-joined definition names "space".
  const key = event.key === " " ? "space" : event.key.toLowerCase();
  return (
    key === parts.at(-1) &&
    (mod ? event.ctrlKey || event.metaKey : !event.ctrlKey && !event.metaKey) &&
    event.shiftKey === parts.includes("shift") &&
    event.altKey === parts.includes("alt")
  );
}
