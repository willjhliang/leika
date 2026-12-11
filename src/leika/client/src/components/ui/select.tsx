import { ChevronDownIcon, CheckIcon, ChevronUpIcon } from "lucide-react";
import { Select as SelectPrimitive } from "@base-ui/react/select";

import { buttonVariants } from "@/components/ui/button";
import { POPUP_MOTION } from "@/components/ui/popup";
import { HoverScrollText } from "@/components/HoverScrollText";
import { cn, slotted } from "@/lib/utils";

export const Select = SelectPrimitive.Root;

export const SelectGroup = slotted(
  SelectPrimitive.Group,
  "select-group",
  "scroll-my-1 p-1",
);

export const SelectValue = slotted(
  SelectPrimitive.Value,
  "select-value",
  "flex flex-1 text-left",
);

export function SelectTrigger({
  className,
  size = "default",
  variant = "default",
  children,
  ...props
}: SelectPrimitive.Trigger.Props & {
  size?: "xs" | "sm" | "default";
  variant?: "default" | "ghost";
}) {
  return (
    <SelectPrimitive.Trigger
      data-slot="select-trigger"
      data-size={size}
      className={cn(
        variant === "ghost"
          ? buttonVariants({ variant: "ghost", size })
          : // The same Rex field as Input.
            "flex w-fit items-center justify-between gap-1.5 rounded-md border border-(--leika-hairline) bg-card py-2 pr-2 pl-2.5 text-sm whitespace-nowrap transition-[color,box-shadow,border-color] outline-none select-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive data-placeholder:text-muted-foreground data-[size=xs]:h-6 data-[size=xs]:py-0 data-[size=xs]:rounded-[min(var(--radius-md),10px)] data-[size=default]:h-8 data-[size=sm]:h-7 data-[size=sm]:rounded-[min(var(--radius-md),10px)] *:data-[slot=select-value]:line-clamp-1 *:data-[slot=select-value]:flex *:data-[slot=select-value]:items-center *:data-[slot=select-value]:gap-1.5 dark:aria-invalid:border-destructive/50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        "w-fit",
        className,
      )}
      {...props}
    >
      {children}
      <SelectPrimitive.Icon
        render={
          <ChevronDownIcon
            className={cn(
              "pointer-events-none",
              size === "xs" ? "size-3" : "size-3.5",
              variant === "default" && "text-muted-foreground",
            )}
          />
        }
      />
    </SelectPrimitive.Trigger>
  );
}

const SCROLL_ARROW_CLASS =
  "z-10 flex w-full cursor-default items-center justify-center bg-popover py-1 [&_svg:not([class*='size-'])]:size-3.5";

export function SelectContent({
  className,
  children,
  side,
  align,
  alignItemWithTrigger = true,
  container,
  ...props
}: SelectPrimitive.Popup.Props &
  Pick<
    SelectPrimitive.Positioner.Props,
    "align" | "side" | "alignItemWithTrigger"
  > & {
    /** Keep the popup inside a fullscreen element when one owns the trigger. */
    container?: SelectPrimitive.Portal.Props["container"];
  }) {
  return (
    <SelectPrimitive.Portal container={container}>
      <SelectPrimitive.Positioner
        side={side}
        sideOffset={4}
        align={align}
        alignItemWithTrigger={alignItemWithTrigger}
        className="isolate z-50"
      >
        {/* As wide as the longest option, never narrower than the trigger or
            9rem, and at most --leika-menu-max-width. */}
        <SelectPrimitive.Popup
          data-slot="select-content"
          data-align-trigger={alignItemWithTrigger}
          className={cn(
            "cn-menu-target cn-menu-translucent relative isolate z-50 max-h-(--available-height) w-max max-w-(--leika-menu-max-width) min-w-[max(var(--anchor-width),--spacing(36))] origin-(--transform-origin) overflow-x-hidden overflow-y-auto rounded-xl bg-popover text-popover-foreground shadow-(--leika-shadow-floating) duration-100 data-[align-trigger=true]:animate-none",
            POPUP_MOTION,
            className,
          )}
          {...props}
        >
          <SelectPrimitive.ScrollUpArrow
            data-slot="select-scroll-up-button"
            className={cn("top-0", SCROLL_ARROW_CLASS)}
          >
            <ChevronUpIcon />
          </SelectPrimitive.ScrollUpArrow>
          <SelectPrimitive.List>{children}</SelectPrimitive.List>
          <SelectPrimitive.ScrollDownArrow
            data-slot="select-scroll-down-button"
            className={cn("bottom-0", SCROLL_ARROW_CLASS)}
          >
            <ChevronDownIcon />
          </SelectPrimitive.ScrollDownArrow>
        </SelectPrimitive.Popup>
      </SelectPrimitive.Positioner>
    </SelectPrimitive.Portal>
  );
}

export function SelectItem({
  className,
  children,
  ...props
}: SelectPrimitive.Item.Props) {
  return (
    <SelectPrimitive.Item
      data-slot="select-item"
      // The check's gutter is reserved only on the row that shows the check.
      className={cn(
        "relative flex w-full cursor-default items-center gap-1.5 rounded-md py-1 pr-1.5 pl-1.5 text-sm outline-hidden select-none focus:bg-accent focus:text-accent-foreground not-data-[variant=destructive]:focus:**:text-accent-foreground data-disabled:pointer-events-none data-disabled:opacity-50 data-[selected]:pr-8 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5 *:[span]:last:flex *:[span]:last:items-center *:[span]:last:gap-2",
        className,
      )}
      {...props}
    >
      <SelectPrimitive.ItemText className="min-w-0 flex-1">
        <HoverScrollText className="w-full">{children}</HoverScrollText>
      </SelectPrimitive.ItemText>
      <SelectPrimitive.ItemIndicator
        render={
          <span className="pointer-events-none absolute right-2 flex size-4 items-center justify-center" />
        }
      >
        <CheckIcon className="pointer-events-none" />
      </SelectPrimitive.ItemIndicator>
    </SelectPrimitive.Item>
  );
}
