import * as React from "react";

import { Button } from "@/components/ui/button";
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxLimitNote,
  ComboboxList,
  ComboboxTrigger,
  ComboboxValue,
  ComboboxWidthSizer,
} from "@/components/ui/combobox";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiDropdownMessage } from "../WebsocketMessages";
import { GuiInputRow } from "./common";
import { HoverScrollText } from "./HoverScrollText";

/** The most options an open dropdown draws. Each drawn option registers with
 * Base UI, so thousands take seconds to open: a longer list is searchable and
 * draws only its first matches. */
const OPTION_LIMIT = 100;

/** A Select that opens with the current option under the cursor, or, when
 * `searchable` or longer than `OPTION_LIMIT`, a Combobox whose popup filters
 * the options. */
export default function DropdownComponent({
  uuid,
  value,
  props: { hint, label, disabled, options, searchable },
}: GuiDropdownMessage) {
  const { setValue, messageSender } = useGuiComponent();
  // SelectValue renders the trigger's label from these pairs.
  const items = React.useMemo(
    () => options.map((option) => ({ label: option, value: option })),
    [options],
  );
  const shared = {
    value,
    disabled,
    onValueChange: (next: string | null) => {
      if (next !== null) setValue(uuid, next);
    },
    onOpenChange: (open: boolean) => {
      if (open)
        messageSender(
          { type: "GuiDropdownOpenMessage", uuid },
          { coalesce: false },
        );
    },
  };
  // A searchable list's popup. Keys typed at its trigger, before it opens
  // (a frame after a click) or before its search has focus, which it takes
  // as it mounts, open it and are typed into the search, rather than reach
  // the trigger's typeahead, which would choose an option.
  const [searching, setSearching] = React.useState(false);
  const typedAhead = React.useRef("");
  const focusSearch = React.useCallback(
    (input: HTMLInputElement | null) => input?.focus(),
    [],
  );
  /** Type the keys typed at the trigger into the search, over an old query,
   * as an edit of the field's own: Base UI highlights the first match, for
   * Enter to pick, only for typed text. Deferred past the commit that mounts
   * the field, which would undo the edit. */
  const takeTypedAhead = (input: HTMLInputElement) =>
    queueMicrotask(() => {
      if (typedAhead.current === "") return;
      input.select();
      document.execCommand("insertText", false, typedAhead.current);
      typedAhead.current = "";
    });
  const setSearchOpen = (open: boolean) => {
    if (!open) typedAhead.current = "";
    setSearching(open);
    shared.onOpenChange(open);
  };
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      {(control) =>
        searchable || options.length > OPTION_LIMIT ? (
          // Modal like Select, so a click over an embedded iframe dismisses it.
          // The first match is highlighted as the viewer types, so Enter picks it.
          <Combobox
            modal
            autoHighlight
            limit={OPTION_LIMIT}
            items={options}
            itemToStringLabel={(option: string) => option}
            itemToStringValue={(option: string) => option}
            {...shared}
            open={searching}
            onOpenChange={setSearchOpen}
          >
            <ComboboxTrigger
              {...control}
              onKeyDown={(event) => {
                const { key, ctrlKey, metaKey, altKey } = event;
                if (key.length !== 1 || ctrlKey || metaKey || altKey) return;
                // Space opens a closed trigger, as it presses any button.
                if (key === " " && !searching) return;
                event.preventDefault();
                event.preventBaseUIHandler();
                typedAhead.current += key;
                if (!searching) setSearchOpen(true);
              }}
              render={
                <Button
                  variant="outline"
                  className="w-full justify-between"
                  disabled={disabled}
                />
              }
            >
              <ComboboxValue>
                {(selected: string | null) => (
                  <HoverScrollText className="flex-1 text-left">
                    {selected ?? "Select…"}
                  </HoverScrollText>
                )}
              </ComboboxValue>
            </ComboboxTrigger>
            <ComboboxContent>
              <ComboboxInput
                ref={focusSearch}
                onFocus={(event) => takeTypedAhead(event.currentTarget)}
                placeholder="Search…"
                aria-label="Search options"
              />
              <ComboboxEmpty>No options found.</ComboboxEmpty>
              <ComboboxList>
                {(option: string) => (
                  <ComboboxItem key={option} value={option}>
                    {option}
                  </ComboboxItem>
                )}
              </ComboboxList>
              <ComboboxLimitNote limit={OPTION_LIMIT} />
              <ComboboxWidthSizer labels={options} />
            </ComboboxContent>
          </Combobox>
        ) : (
          <Select items={items} {...shared}>
            <SelectTrigger {...control} className="w-full" disabled={disabled}>
              {/* The trigger makes its value a flex box, where no ellipsis
                works; `block!` outranks the trigger's child selector. */}
              <SelectValue className="block! min-w-0">
                <HoverScrollText>{value}</HoverScrollText>
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {options.map((option) => (
                  <SelectItem key={option} value={option}>
                    {option}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
        )
      }
    </GuiInputRow>
  );
}
