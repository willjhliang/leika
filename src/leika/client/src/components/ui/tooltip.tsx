import { Tooltip as TooltipPrimitive } from "@base-ui/react/tooltip";
import * as React from "react";

import { cn } from "@/lib/utils";
import { keyboardFocusOpensHint, noteKeys } from "@/components/ui/hintFocus";
import { POPUP_MOTION } from "@/components/ui/popup";

/** The tooltips' provider, which also notes the latest key. */
export function TooltipProvider(props: TooltipPrimitive.Provider.Props) {
  React.useEffect(() => {
    const listening = new AbortController();
    noteKeys(listening.signal);
    return () => listening.abort();
  }, []);
  return <TooltipPrimitive.Provider {...props} />;
}

/** A tooltip that keyboard focus on its trigger opens, as
 * `keyboardFocusOpensHint` says. */
export function Tooltip({
  onOpenChange,
  ...props
}: TooltipPrimitive.Root.Props) {
  return (
    <TooltipPrimitive.Root
      onOpenChange={(open, details) => {
        if (
          open &&
          details.reason === "trigger-focus" &&
          !keyboardFocusOpensHint(details.event.target as Element)
        )
          return details.cancel();
        onOpenChange?.(open, details);
      }}
      {...props}
    />
  );
}
/** Unslotted: it renders the element it is given, which keeps its own
 * `data-slot`. */
export const TooltipTrigger = TooltipPrimitive.Trigger;

/** A tooltip's popup, above its trigger, or with `anchor` above that. */
export function TooltipContent({
  className,
  children,
  anchor,
  align,
  ...props
}: TooltipPrimitive.Popup.Props &
  Pick<TooltipPrimitive.Positioner.Props, "anchor" | "align">) {
  return (
    <TooltipPrimitive.Portal>
      {/* Far enough out that the arrow's tip clears the 3px focus ring of
          the control it names. */}
      <TooltipPrimitive.Positioner
        sideOffset={9}
        anchor={anchor}
        align={align}
        className="isolate z-50"
      >
        <TooltipPrimitive.Popup
          data-slot="tooltip-content"
          className={cn(
            "z-50 inline-flex w-fit max-w-xs origin-(--transform-origin) items-center gap-1.5 rounded-md bg-foreground px-3 py-1.5 text-xs text-background shadow-md has-data-[slot=kbd]:pr-1.5 **:data-[slot=kbd]:relative **:data-[slot=kbd]:isolate **:data-[slot=kbd]:z-50 **:data-[slot=kbd]:rounded-sm",
            POPUP_MOTION,
            // A follow-up hint (in the delay group, or opened by focus) and
            // the one it replaces switch at once.
            "data-instant:transition-none",
            className,
          )}
          {...props}
        >
          {children}
          <TooltipPrimitive.Arrow className="z-50 size-2.5 translate-y-[calc(-50%-2px)] rotate-45 rounded-xs bg-foreground fill-foreground data-[side=bottom]:top-1 data-[side=inline-end]:top-1/2! data-[side=inline-end]:-left-1 data-[side=inline-end]:-translate-y-1/2 data-[side=inline-start]:top-1/2! data-[side=inline-start]:-right-1 data-[side=inline-start]:-translate-y-1/2 data-[side=left]:top-1/2! data-[side=left]:-right-1 data-[side=left]:-translate-y-1/2 data-[side=right]:top-1/2! data-[side=right]:-left-1 data-[side=right]:-translate-y-1/2 data-[side=top]:-bottom-2.5" />
        </TooltipPrimitive.Popup>
      </TooltipPrimitive.Positioner>
    </TooltipPrimitive.Portal>
  );
}
