import { Radio as RadioPrimitive } from "@base-ui/react/radio";
import { RadioGroup as RadioGroupPrimitive } from "@base-ui/react/radio-group";

import { cn, slotted } from "@/lib/utils";

// Filled and edged like Checkbox, to read on the chrome and on a card.
const RADIO_ITEM_CLASS_NAME =
  "relative flex aspect-square size-4 shrink-0 rounded-full corner-round border border-(--leika-edge) bg-(--leika-field) bg-clip-padding outline-none after:absolute after:-inset-x-3 after:-inset-y-2 aria-invalid:border-destructive aria-invalid:aria-checked:border-primary data-checked:border-primary data-checked:bg-primary data-checked:text-primary-foreground";

const RADIO_DOT = (
  <span className="absolute top-1/2 left-1/2 size-2 -translate-x-1/2 -translate-y-1/2 rounded-full corner-round bg-primary-foreground" />
);

export const RadioGroup = slotted(
  RadioGroupPrimitive,
  "radio-group",
  "grid w-full gap-2",
);

export function RadioGroupItem({
  className,
  ...props
}: RadioPrimitive.Root.Props) {
  return (
    <RadioPrimitive.Root
      data-slot="radio-group-item"
      className={cn(
        "group/radio-group-item peer focus-visible:focus-ring disabled:cursor-not-allowed disabled:opacity-50",
        RADIO_ITEM_CLASS_NAME,
        className,
      )}
      {...props}
    >
      <RadioPrimitive.Indicator
        data-slot="radio-group-indicator"
        className="flex size-4 items-center justify-center"
      >
        {RADIO_DOT}
      </RadioPrimitive.Indicator>
    </RadioPrimitive.Root>
  );
}

/** A native radio wearing the item's look, for rows that also hold a text
 * field: Base UI's roving-focus group would take that field's arrow keys. */
export function NativeRadioGroupItem({
  className,
  checked = false,
  disabled = false,
  ...props
}: Omit<React.ComponentPropsWithoutRef<"input">, "type">) {
  return (
    <label
      data-slot="radio-group-item"
      data-checked={checked ? "" : undefined}
      data-disabled={disabled ? "" : undefined}
      className={cn(
        RADIO_ITEM_CLASS_NAME,
        "has-[:focus-visible]:focus-ring data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className,
      )}
    >
      <input
        type="radio"
        checked={checked}
        disabled={disabled}
        className="absolute inset-0 z-10 m-0 size-full cursor-pointer opacity-0 disabled:cursor-not-allowed"
        {...props}
      />
      {checked && (
        <span
          aria-hidden="true"
          data-slot="radio-group-indicator"
          className="flex size-4 items-center justify-center"
        >
          {RADIO_DOT}
        </span>
      )}
    </label>
  );
}
