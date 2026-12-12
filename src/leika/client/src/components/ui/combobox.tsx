import { ChevronDownIcon, CheckIcon } from "lucide-react";
import { Combobox as ComboboxPrimitive } from "@base-ui/react";

import { cn, slotted } from "@/lib/utils";
import { HoverScrollText } from "@/components/HoverScrollText";
import { Input } from "@/components/ui/input";
import { InputGroup } from "@/components/ui/input-group";
import { FLOATING_SURFACE, POPUP_MOTION } from "@/components/ui/popup";

export const Combobox = ComboboxPrimitive.Root;

export const ComboboxValue = slotted(ComboboxPrimitive.Value, "combobox-value");

export function ComboboxTrigger({
  className,
  children,
  ...props
}: ComboboxPrimitive.Trigger.Props) {
  return (
    <ComboboxPrimitive.Trigger
      data-slot="combobox-trigger"
      className={cn("[&_svg:not([class*='size-'])]:size-3.5", className)}
      {...props}
    >
      {children}
      <ChevronDownIcon className="pointer-events-none size-3.5 text-muted-foreground" />
    </ComboboxPrimitive.Trigger>
  );
}

/** The popup's search box. The group, not the input inside it, shows focus. */
export function ComboboxInput({
  className,
  disabled = false,
  ...props
}: ComboboxPrimitive.Input.Props) {
  return (
    <InputGroup className={cn("w-auto", className)}>
      <ComboboxPrimitive.Input
        render={
          <Input
            data-slot="input-group-control"
            disabled={disabled}
            className="flex-1 rounded-none border-0 bg-transparent pr-3.5 shadow-none focus-visible:ring-0 disabled:bg-transparent dark:bg-transparent dark:disabled:bg-transparent"
          />
        }
        {...props}
      />
    </InputGroup>
  );
}

export function ComboboxContent({
  className,
  ...props
}: ComboboxPrimitive.Popup.Props) {
  return (
    <ComboboxPrimitive.Portal>
      <ComboboxPrimitive.Positioner
        sideOffset={6}
        align="start"
        className="isolate z-50"
      >
        {/* As wide as the longest option (held while filtering by
            ComboboxWidthSizer), up to a viewport cap: --available-width
            would stop it growing toward the side it can flip to. */}
        <ComboboxPrimitive.Popup
          data-slot="combobox-content"
          className={cn(
            "group/combobox-content relative max-h-(--available-height) w-max max-w-(--leika-menu-max-width) min-w-[calc(var(--anchor-width)+--spacing(7))] origin-(--transform-origin) overflow-hidden bg-popover text-popover-foreground *:data-[slot=input-group]:m-1 *:data-[slot=input-group]:rounded-[calc(var(--leika-panel-radius)-var(--spacing))] *:data-[slot=input-group]:mb-0 *:data-[slot=input-group]:h-8 *:data-[slot=input-group]:border-input/30 *:data-[slot=input-group]:bg-input/30 *:data-[slot=input-group]:shadow-none *:data-[slot=input-group]:contain-inline-size",
            FLOATING_SURFACE,
            POPUP_MOTION,
            className,
          )}
          {...props}
        />
      </ComboboxPrimitive.Positioner>
    </ComboboxPrimitive.Portal>
  );
}

export const ComboboxList = slotted(
  ComboboxPrimitive.List,
  "combobox-list",
  "no-scrollbar max-h-[min(calc(--spacing(72)---spacing(9)),calc(var(--available-height)---spacing(9)))] scroll-py-1 overflow-y-auto overscroll-contain p-1 data-empty:p-0",
);

export function ComboboxItem({
  className,
  children,
  ...props
}: ComboboxPrimitive.Item.Props) {
  return (
    <ComboboxPrimitive.Item
      data-slot="combobox-item"
      // The check's gutter is reserved only on the row that shows the check.
      className={cn(
        "relative flex w-full cursor-default items-center gap-2 rounded-[calc(var(--leika-panel-radius)-var(--spacing))] py-1 pr-1.5 pl-1.5 text-sm outline-hidden select-none data-highlighted:bg-accent data-highlighted:text-accent-foreground not-data-[variant=destructive]:data-highlighted:**:text-accent-foreground data-disabled:pointer-events-none data-disabled:opacity-50 data-[selected]:pr-8 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        className,
      )}
      {...props}
    >
      <HoverScrollText className="flex-1">{children}</HoverScrollText>
      <ComboboxPrimitive.ItemIndicator
        render={
          <span className="pointer-events-none absolute right-2 flex size-4 items-center justify-center" />
        }
      >
        <CheckIcon className="pointer-events-none" />
      </ComboboxPrimitive.ItemIndicator>
    </ComboboxPrimitive.Item>
  );
}

/** Every label in an invisible zero-height block, so the popup keeps the
 * widest option's width while filtering. Padding: list `p-1` + a selected
 * item's. */
export function ComboboxWidthSizer({ labels }: { labels: readonly string[] }) {
  return (
    <div
      aria-hidden
      className="invisible h-0 overflow-hidden pr-9 pl-2.5 text-sm whitespace-pre-line"
    >
      {labels.join("\n")}
    </div>
  );
}

/** Says the list stops at `limit` matches, once it does. It wraps to the
 * popup's width rather than widening it. */
export function ComboboxLimitNote({ limit }: { limit: number }) {
  if (ComboboxPrimitive.useFilteredItems().length < limit) return null;
  return (
    <div
      data-slot="combobox-limit-note"
      className="w-0 min-w-full px-2.5 py-1.5 text-xs text-muted-foreground"
    >
      Showing the first {limit} matches. Type to narrow the list.
    </div>
  );
}

export const ComboboxEmpty = slotted(
  ComboboxPrimitive.Empty,
  "combobox-empty",
  "hidden w-full justify-center py-2 text-center text-sm text-muted-foreground group-data-empty/combobox-content:flex",
);
