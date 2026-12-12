import { XIcon } from "lucide-react";
import * as React from "react";
import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";

import { cn, slotted } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export const Dialog = DialogPrimitive.Root;

export function DialogContent({
  className,
  children,
  showCloseButton = true,
  presentation = "dialog",
  ...props
}: DialogPrimitive.Popup.Props & {
  showCloseButton?: boolean;
  /** `viewer`, every preview's presentation, is opaque from its first frame;
   * `dialog` keeps the standard motion. */
  presentation?: "dialog" | "viewer";
}) {
  const dialogInstance = React.useId();
  const animated = presentation === "dialog";
  return (
    <DialogPrimitive.Portal data-slot="dialog-portal">
      {/* Base UI skips a nested dialog's backdrop by default; a nested viewer
          keeps its own dim layer and outside-click target. */}
      <DialogPrimitive.Backdrop
        forceRender
        data-slot="dialog-overlay"
        data-dialog-instance={dialogInstance}
        data-dialog-presentation={presentation}
        className={cn(
          "fixed inset-0 isolate z-50 bg-black/10",
          animated &&
            "duration-100 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0",
        )}
      />
      <DialogPrimitive.Popup
        data-slot="dialog-content"
        data-dialog-instance={dialogInstance}
        data-dialog-presentation={presentation}
        className={cn(
          "fixed top-1/2 left-1/2 z-50 grid w-full max-w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 gap-4 rounded-xl bg-popover p-4 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none sm:max-w-sm",
          animated &&
            "duration-100 data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0 data-closed:zoom-out-95",
          className,
        )}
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
  "cn-font-heading text-base leading-none font-medium",
);

export const DialogDescription = slotted(
  DialogPrimitive.Description,
  "dialog-description",
  "text-sm text-muted-foreground *:[a]:underline *:[a]:underline-offset-3 *:[a]:hover:text-foreground",
);
