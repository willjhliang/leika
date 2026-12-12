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
import { useSelectedPageCommands } from "./ControlPanel/GuiState";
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
import { isMac } from "./utils/platform";
import { useViewer } from "./ViewerContext";

/** Modifier keycaps: symbols on a Mac, names elsewhere. */
const KEYCAPS: Record<string, string> = isMac
  ? { "cmd/ctrl": "⌘", shift: "⇧", alt: "⌥" }
  : { "cmd/ctrl": "Ctrl", shift: "Shift", alt: "Alt" };

const keycaps = (key: HotkeyKey, modifier: KeyModifier) =>
  [...(modifier?.split("+") ?? []), key].map((part) => KEYCAPS[part] ?? part);

/** Rank by label and description; an item's value is its id. */
const filterCommand = (_id: string, search: string, keywords?: string[]) =>
  defaultFilter(keywords?.join(" ") ?? "", search);

/** The selected page's commands: searchable in a palette, and bound to their
 * hotkeys. */
export function CommandPalette() {
  const viewer = useViewer();
  const commands = useSelectedPageCommands();
  const opened = commandPalette.useOpen();
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const hasCommands = Object.keys(commands).length > 0;

  useEffect(() => {
    if (!opened) return;
    setQuery("");
    const frame = requestAnimationFrame(() => inputRef.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, [opened]);
  useEffect(() => {
    if (!hasCommands && opened) commandPalette.close();
  }, [hasCommands, opened]);

  const hotkeys = useMemo((): HotkeyBinding[] => {
    if (!hasCommands) return [];
    const trigger = (uuid: string) => () =>
      viewer.mutable.current.sendMessage({
        type: "CommandTriggerMessage",
        uuid,
      });
    return [
      ["mod+k", commandPalette.open],
      ["mod+shift+p", commandPalette.open],
      ...Object.values(commands)
        .filter(({ props }) => props.hotkey !== null && !props.disabled)
        .map(({ uuid, props }): HotkeyBinding => [
          commandHotkey(props.hotkey!, props.modifier),
          trigger(uuid),
        ]),
    ];
  }, [commands, hasCommands, viewer]);
  useHotkeys(hotkeys);

  if (!hasCommands) return null;
  return (
    <CommandDialog
      open={opened}
      onOpenChange={(open) => {
        if (!open) commandPalette.close();
      }}
      title="Commands"
      description="Search for a registered Leika command."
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
          placeholder="Search commands..."
          onValueChange={setQuery}
        />
        <CommandList id="leika-command-list" data-leika-command-list>
          <CommandEmpty>No matching commands...</CommandEmpty>
          {/* The group insets the items from the popup's edges, and its
              heading spaces the list from the search box. */}
          <CommandGroup heading="Commands">
            {Object.values(commands).map(({ uuid, props }) => (
              <CommandItem
                key={uuid}
                id={"leika-command-" + uuid}
                value={uuid}
                keywords={[props.label, props.description ?? ""]}
                className="in-data-[slot=dialog-content]:rounded-md!"
                data-leika-command-action
                disabled={props.disabled}
                onSelect={() => {
                  if (props.disabled) return;
                  commandPalette.close();
                  viewer.mutable.current.sendMessage({
                    type: "CommandTriggerMessage",
                    uuid,
                  });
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
                          className="inline-flex h-4.5 min-w-4.5 items-center justify-center rounded-[4px] bg-muted px-1 text-[10px] leading-none font-medium text-muted-foreground group-data-selected/command-item:bg-card group-data-selected/command-item:shadow-(--leika-shadow-raised)"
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
