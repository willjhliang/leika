import * as React from "react";

import { Button } from "@/components/ui/button";
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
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

/** A Select that opens with the current option under the cursor, or when
 * `searchable` a Combobox whose popup filters the options. */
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
  return (
    <GuiInputRow {...{ uuid, hint, label, disabled }}>
      {searchable ? (
        // Modal like Select, so a click over an embedded iframe dismisses it.
        <Combobox
          modal
          items={options}
          itemToStringLabel={(option: string) => option}
          itemToStringValue={(option: string) => option}
          {...shared}
        >
          <ComboboxTrigger
            id={uuid}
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
            <ComboboxInput placeholder="Search…" aria-label="Search options" />
            <ComboboxEmpty>No options found.</ComboboxEmpty>
            <ComboboxList>
              {(option: string) => (
                <ComboboxItem key={option} value={option}>
                  {option}
                </ComboboxItem>
              )}
            </ComboboxList>
            <ComboboxWidthSizer labels={options} />
          </ComboboxContent>
        </Combobox>
      ) : (
        <Select items={items} {...shared}>
          <SelectTrigger id={uuid} className="w-full" disabled={disabled}>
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
      )}
    </GuiInputRow>
  );
}
