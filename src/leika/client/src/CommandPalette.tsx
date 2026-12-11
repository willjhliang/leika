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
import { HoverScrollText } from "./components/HoverScrollText";
import { defaultFilter } from "cmdk";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useViewer } from "./ViewerContext";
import { useSelectedPageCommands } from "./ControlPanel/pageGui";
import {
  commandPalette,
  useCommandPaletteOpen,
} from "./CommandPaletteController";
import {
  activatesControl,
  commandHotkey,
  hotkeyMatches,
  type HotkeyBinding,
  type HotkeyKey,
  type KeyModifier,
} from "./commandHotkeys";
import { isFormElement } from "./utils/isFormElement";
import { isMac } from "./utils/platform";

const MAC_KEYCAPS: Record<string, string> = {
  "cmd/ctrl": "⌘",
  shift: "⇧",
  alt: "⌥",
};
const KEYCAPS: Record<string, string> = {
  "cmd/ctrl": "Ctrl",
  shift: "Shift",
  alt: "Alt",
};

/** A hotkey's keys as drawn, one keycap each: symbols on a Mac, names
 * elsewhere. */
function hotkeyKeycaps(key: HotkeyKey, modifier: KeyModifier): string[] {
  const parts = modifier === null ? [key] : [...modifier.split("+"), key];
  return parts.map((part) => (isMac ? MAC_KEYCAPS : KEYCAPS)[part] ?? part);
}

/** Rank by label and description; an item's value is its id. */
function filterCommand(_id: string, search: string, keywords?: string[]) {
  return defaultFilter(keywords?.join(" ") ?? "", search);
}

/** The selected page's commands: searchable in a palette, and bound to their
 * hotkeys. */
export function CommandPalette() {
  const viewer = useViewer();
  const commands = useSelectedPageCommands();
  const opened = useCommandPaletteOpen();
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const hasCommands = Object.keys(commands).length > 0;

  const trigger = useCallback(
    (uuid: string) =>
      viewer.mutable.current.sendMessage({
        type: "CommandTriggerMessage",
        uuid,
      }),
    [viewer],
  );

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
    const open = () => commandPalette.open();
    return [
      ["mod+k", open],
      ["mod+shift+p", open],
      ...Object.values(commands).flatMap(({ uuid, props }): HotkeyBinding[] =>
        props.hotkey === null || props.disabled
          ? []
          : [
              [
                commandHotkey(props.hotkey, props.modifier),
                () => trigger(uuid),
              ],
            ],
      ),
    ];
  }, [commands, hasCommands, trigger]);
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
                // Descriptions are not shown, but they stay searchable.
                keywords={[props.label, props.description ?? ""]}
                className="in-data-[slot=dialog-content]:rounded-md!"
                data-leika-command-action
                disabled={props.disabled}
                onSelect={() => {
                  if (props.disabled) return;
                  commandPalette.close();
                  trigger(uuid);
                }}
              >
                {props._icon_html ? (
                  <span
                    aria-hidden="true"
                    className="flex items-center"
                    dangerouslySetInnerHTML={{ __html: props._icon_html }}
                  />
                ) : null}
                <HoverScrollText className="flex-1">
                  {props.label}
                </HoverScrollText>
                {props.hotkey ? (
                  <CommandShortcut className="flex gap-0.5 tracking-normal">
                    {hotkeyKeycaps(props.hotkey, props.modifier).map(
                      (keycap, index) => (
                        <kbd
                          key={index}
                          className="inline-flex h-4.5 min-w-4.5 items-center justify-center rounded-[4px] bg-muted px-1 font-sans text-[10px] leading-none font-medium text-muted-foreground group-data-selected/command-item:bg-card group-data-selected/command-item:shadow-(--leika-shadow-raised)"
                        >
                          {keycap}
                        </kbd>
                      ),
                    )}
                  </CommandShortcut>
                ) : null}
              </CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
      </Command>
    </CommandDialog>
  );
}

/** Bind window-level hotkeys, ignoring keystrokes typed into form fields,
 * Space or Enter on a control they activate, and keys something else (a
 * popup, a drag, pane zoom) has already handled. */
function useHotkeys(hotkeys: readonly HotkeyBinding[]) {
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
