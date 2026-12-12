import { Tooltip as TooltipPrimitive } from "@base-ui/react/tooltip";
import * as React from "react";

import { cn } from "@/lib/utils";
import { POPUP_MOTION } from "@/components/ui/popup";

/** Keys that act rather than move focus. Focus that moves after one is a
 * closing popup or dialog handing it back to its trigger, or an action
 * placing it, and the hint it would open covers what the key just showed and
 * takes the next Escape. */
const ACTING_KEYS = new Set(["Escape", "Enter", " "]);
let acted = false;

/** The tooltips' provider, which also notes whether the latest key acted. */
export function TooltipProvider(props: TooltipPrimitive.Provider.Props) {
  React.useEffect(() => {
    const listening = new AbortController();
    const options = { capture: true, signal: listening.signal };
    window.addEventListener(
      "keydown",
      (event) => {
        acted = ACTING_KEYS.has(event.key);
      },
      options,
    );
    window.addEventListener(
      "pointerdown",
      () => {
        acted = false;
      },
      options,
    );
    return () => listening.abort();
  }, []);
  return <TooltipPrimitive.Provider {...props} />;
}

/** A tooltip that keyboard focus opens, unless Escape, Enter or Space moved
 * that focus. */
export function Tooltip({
  onOpenChange,
  ...props
}: TooltipPrimitive.Root.Props) {
  return (
    <TooltipPrimitive.Root
      onOpenChange={(open, details) => {
        if (open && acted && details.reason === "trigger-focus")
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

export function TooltipContent({
  className,
  children,
  ...props
}: TooltipPrimitive.Popup.Props) {
  return (
    <TooltipPrimitive.Portal>
      {/* Far enough out that the arrow's tip clears the 3px focus ring of
          the control it names. */}
      <TooltipPrimitive.Positioner sideOffset={9} className="isolate z-50">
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
