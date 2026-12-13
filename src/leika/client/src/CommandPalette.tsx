import { defaultFilter } from "cmdk";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  commandHotkey,
  commandPalette,
  type HotkeyBinding,
  type HotkeyKey,
  type KeyModifier,
  useHotkeys,
} from "./commandHotkeys";
import { HoverScrollText } from "./components/HoverScrollText";
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from "./components/ui/command";
import { usePaletteCommands } from "./paletteCommands";
import { isMac } from "./utils/platform";

/** Modifier keycaps: symbols on a Mac, names elsewhere. */
const KEYCAPS: Record<string, string> = isMac
  ? { "cmd/ctrl": "⌘", shift: "⇧", alt: "⌥" }
  : { "cmd/ctrl": "Ctrl", shift: "Shift", alt: "Alt" };

const keycaps = (key: HotkeyKey, modifier: KeyModifier) =>
  [...(modifier?.split("+") ?? []), key].map((part) => KEYCAPS[part] ?? part);

/** Rank by label and description; an item's value is its id. */
const filterCommand = (_id: string, search: string, keywords?: string[]) =>
  defaultFilter(keywords?.join(" ") ?? "", search);

/** The command palette: what `usePaletteCommands` offers, searchable in a
 * dialog and bound to their hotkeys. */
export function CommandPalette() {
  const commands = usePaletteCommands();
  const opened = commandPalette.useOpen();
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const hasCommands = commands.length > 0;

  useEffect(() => {
    if (!opened) return;
    setQuery("");
    const frame = requestAnimationFrame(() => inputRef.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, [opened]);
  useEffect(() => {
    if (!hasCommands && opened) commandPalette.close();
  }, [hasCommands, opened]);

  const hotkeys = useMemo(
    (): HotkeyBinding[] =>
      hasCommands
        ? [
            ["mod+k", commandPalette.open],
            ["mod+shift+p", commandPalette.open],
            ...commands
              .filter(({ props }) => props.hotkey !== null && !props.disabled)
              .map(({ props, run }): HotkeyBinding => [
                commandHotkey(props.hotkey!, props.modifier),
                run,
              ]),
          ]
        : [],
    [commands, hasCommands],
  );
  useHotkeys(hotkeys);

  if (!hasCommands) return null;
  return (
    <CommandDialog
      open={opened}
      onOpenChange={(open) => {
        if (!open) commandPalette.close();
      }}
      title="Commands"
      description="Search for a command to run."
    >
      <Command
        data-leika-command-palette
        label="Search commands"
        filter={filterCommand}
      >
        <CommandInput
          ref={inputRef}
          aria-label="Search commands"
          aria-controls="leika-command-list"
          value={query}
          placeholder="Search commands…"
          onValueChange={setQuery}
        />
        <CommandList
          id="leika-command-list"
          label="Commands"
          data-leika-command-list
        >
          <CommandEmpty>No commands found.</CommandEmpty>
          {/* The group's padding, with the search box's own, keeps the items
              as far from the search box and the popup's edges as the search
              box is from them. */}
          <CommandGroup>
            {commands.map(({ id, props, run }) => (
              <CommandItem
                key={id}
                id={"leika-command-" + id}
                value={id}
                keywords={[props.label, props.description ?? ""]}
                data-leika-command-action
                disabled={props.disabled}
                onSelect={() => {
                  if (props.disabled) return;
                  commandPalette.close();
                  run();
                }}
              >
                {props._icon_html && (
                  <span
                    aria-hidden="true"
                    className="flex items-center"
                    dangerouslySetInnerHTML={{ __html: props._icon_html }}
                  />
                )}
                <span className="flex min-w-0 flex-1 flex-col">
                  <HoverScrollText>{props.label}</HoverScrollText>
                  {props.description && (
                    <HoverScrollText
                      className="text-xs text-muted-foreground"
                      data-leika-command-description
                    >
                      {props.description}
                    </HoverScrollText>
                  )}
                </span>
                {props.hotkey && (
                  <CommandShortcut className="flex gap-0.5 tracking-normal">
                    {keycaps(props.hotkey, props.modifier).map(
                      (keycap, index) => (
                        <kbd
                          key={index}
                          className="inline-flex h-4.5 min-w-4.5 items-center justify-center rounded-sm bg-muted px-1 text-[10px] leading-none font-medium text-muted-foreground group-data-selected/command-item:bg-card group-data-selected/command-item:shadow-(--leika-shadow-raised)"
                        >
                          {keycap}
                        </kbd>
                      ),
                    )}
                  </CommandShortcut>
                )}
              </CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
      </Command>
    </CommandDialog>
  );
}
