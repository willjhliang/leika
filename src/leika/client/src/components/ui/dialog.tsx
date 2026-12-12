import { XIcon } from "lucide-react";
import * as React from "react";
import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";

import { cn, slotted } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { POPUP_MOTION } from "@/components/ui/popup";

export const Dialog = DialogPrimitive.Root;

export function DialogContent({
  className,
  children,
  showCloseButton = true,
  animated = true,
  finalFocus,
  ...props
}: DialogPrimitive.Popup.Props & {
  showCloseButton?: boolean;
  /** Whether it fades and grows as it opens and closes. Previews skip it to
   * be opaque from their first frame; the command palette, which the
   * keyboard opens, skips it to answer at once. */
  animated?: boolean;
}) {
  // What had focus as the dialog opened, read as its backdrop mounts, before
  // the dialog takes focus. Closing hands focus back to it, or leaves focus
  // on the page if nothing had it: Base UI would fall back to whatever was
  // focused last, such as a button pressed long before.
  const opener = React.useRef<Element | null>(null);
  const noteOpener = React.useCallback((backdrop: HTMLElement | null) => {
    if (backdrop !== null) opener.current = document.activeElement;
  }, []);
  return (
    <DialogPrimitive.Portal data-slot="dialog-portal">
      {/* Base UI skips a nested dialog's backdrop by default; a nested viewer
          keeps its own dim layer and outside-click target. */}
      <DialogPrimitive.Backdrop
        ref={noteOpener}
        forceRender
        data-slot="dialog-overlay"
        className={cn(
          "fixed inset-0 isolate z-50 bg-black/10",
          animated &&
            "transition-opacity duration-100 ease-out data-starting-style:opacity-0 data-ending-style:opacity-0",
        )}
      />
      <DialogPrimitive.Popup
        data-slot="dialog-content"
        className={cn(
          "fixed top-1/2 left-1/2 z-50 grid w-full max-w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 gap-4 rounded-xl panel-surface-popover p-4 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none sm:max-w-sm",
          animated && POPUP_MOTION,
          className,
        )}
        finalFocus={
          finalFocus ??
          (() =>
            opener.current instanceof HTMLElement &&
            opener.current !== document.body &&
            opener.current.isConnected &&
            opener.current)
        }
        {...props}
      >
        {children}
        {showCloseButton && (
          <DialogPrimitive.Close
            data-slot="dialog-close"
            render={
              <Button
                variant="ghost"
                className="absolute top-2 right-2"
                size="icon-sm"
              />
            }
          >
            <XIcon />
            <span className="sr-only">Close</span>
          </DialogPrimitive.Close>
        )}
      </DialogPrimitive.Popup>
    </DialogPrimitive.Portal>
  );
}

export const DialogHeader = slotted(
  "div",
  "dialog-header",
  "flex flex-col gap-2",
);

export const DialogTitle = slotted(
  DialogPrimitive.Title,
  "dialog-title",
  // A path or id with no spaces wraps rather than widening the dialog. Balance
  // is set by its longhand, which leaves wrapping itself to the title, so one
  // that truncates still does.
  "text-base leading-snug font-medium wrap-anywhere [text-wrap-style:balance]",
);

export const DialogDescription = slotted(
  DialogPrimitive.Description,
  "dialog-description",
  "text-sm text-muted-foreground *:[a]:underline *:[a]:underline-offset-3 *:[a]:hover:text-foreground",
);
