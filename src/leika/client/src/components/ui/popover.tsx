import { Popover as PopoverPrimitive } from "@base-ui/react/popover";

import { cn, slotted } from "@/lib/utils";
import { FLOATING_SURFACE, POPUP_MOTION } from "@/components/ui/popup";

export function Popover(props: PopoverPrimitive.Root.Props) {
  // A backdrop catches outside clicks over embedded iframes as well.
  return <PopoverPrimitive.Root modal {...props} />;
}

export const PopoverTrigger = slotted(
  PopoverPrimitive.Trigger,
  "popover-trigger",
);

export function PopoverContent({
  className,
  align,
  anchor,
  keepMounted,
  ...props
}: PopoverPrimitive.Popup.Props &
  Pick<PopoverPrimitive.Positioner.Props, "align" | "anchor"> &
  Pick<PopoverPrimitive.Portal.Props, "keepMounted">) {
  return (
    <PopoverPrimitive.Portal keepMounted={keepMounted}>
      {/* Pass `anchor` where the trigger resizes with state, or the popup
          slides with the edge it aligns to. Its contents sit 8px in and
          8px apart, as a folder's rows do. */}
      <PopoverPrimitive.Positioner
        align={align}
        sideOffset={4}
        anchor={anchor}
        className="isolate z-50"
      >
        <PopoverPrimitive.Popup
          data-slot="popover-content"
          className={cn(
            "z-50 flex w-72 origin-(--transform-origin) flex-col gap-2 panel-surface-popover p-2 text-sm text-popover-foreground outline-hidden",
            FLOATING_SURFACE,
            POPUP_MOTION,
            className,
          )}
          {...props}
        />
      </PopoverPrimitive.Positioner>
    </PopoverPrimitive.Portal>
  );
}

export const PopoverHeader = slotted(
  "div",
  "popover-header",
  "flex flex-col gap-0.5 text-sm",
);
export const PopoverTitle = slotted(
  PopoverPrimitive.Title,
  "popover-title",
  "font-medium",
);
export const PopoverDescription = slotted(
  PopoverPrimitive.Description,
  "popover-description",
  "text-muted-foreground",
);
