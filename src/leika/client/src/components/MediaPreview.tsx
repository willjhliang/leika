import { Maximize2Icon, MaximizeIcon, MinimizeIcon, XIcon } from "lucide-react";
import * as React from "react";
import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { RAISED_CONTROL_CLASS } from "../ControlPanel/headerControl";
import { HintTooltip } from "./common";
import { guiLabelClassName } from "./guiLabelStyles";
import { usePreviewFullscreen } from "./previewFlags";

/** Media with a control that opens its preview, which the media reveals.
 * `inline` draws it on a block `span`, valid inside a Markdown paragraph or
 * link. */
export function MediaSurface({
  subject,
  accessibleLabel,
  inline = false,
  onExpand,
  children,
}: {
  /** Lowercase; completes "Expand ___". */
  subject: string;
  /** A more specific accessible name for repeated controls. */
  accessibleLabel?: string;
  inline?: boolean;
  onExpand: () => void;
  children: React.ReactNode;
}) {
  const label = `Expand ${subject}`;
  const Surface = inline ? "span" : "div";
  return (
    <Surface
      className={inline ? "relative block w-fit max-w-full" : "relative"}
      data-leika-inline-media={inline || undefined}
      data-leika-reveal-region
    >
      {children}
      <HintTooltip hint={label}>
        {/* A GUI row's height, bottom-right, away from titles and legends;
            raised over the media as a pane's zoom button is. */}
        <Button
          variant="ghost"
          size="icon-sm"
          className={cn(
            RAISED_CONTROL_CLASS,
            "absolute right-2 bottom-2 size-6 reveal-overlay",
          )}
          onClick={onExpand}
          aria-label={accessibleLabel ?? label}
        >
          <Maximize2Icon />
        </Button>
      </HintTooltip>
    </Surface>
  );
}

/** An icon button in the preview's title row. Its accessible name is the
 * hint unless given one: a toggle keeps a fixed name, its state in
 * `aria-pressed`, while its hint says what a press does. */
export function PreviewCorner({
  hint,
  ...props
}: React.ComponentProps<typeof Button> & { hint: string }) {
  return (
    <HintTooltip hint={hint}>
      <Button variant="ghost" size="icon-sm" aria-label={hint} {...props} />
    </HintTooltip>
  );
}

/** The popup media opens in, at the width its caller asks for, or the whole
 * window once the reader asks, remembered against `rememberAs` (a source or
 * pane uuid, or a file's name). A `height` makes the body take the room left
 * below the title, which a scrolling document needs. `corners` are the
 * caller's own controls, left to right, placed in the title row before full
 * window and Close.
 *
 * The popup itself takes focus: a focused tooltipped corner would open its
 * tooltip, which swallows the Escape meant for the dialog. Focus returns to
 * the opener after a keyboard close only, since after a pointer close it
 * would draw a ring and tooltip there. */
export function MediaPreview({
  open,
  onOpenChange,
  title,
  rememberAs,
  width,
  height,
  corners,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  rememberAs: string;
  width?: string;
  height?: string;
  corners?: React.ReactNode;
  children: React.ReactNode;
}) {
  const popupRef = React.useRef<HTMLDivElement | null>(null);
  const [fullscreen, setFullscreen] = usePreviewFullscreen(rememberAs);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        ref={popupRef}
        initialFocus={popupRef}
        finalFocus={(closeType) => closeType === "keyboard"}
        // Opaque from the first frame: animating a near-viewport surface over
        // live Plotly canvases makes them part of every opening frame.
        animated={false}
        showCloseButton={false}
        className={cn(
          // With the default `all`, resizes half-interpolated. One column
          // the popup's width: an `auto` one grows to the widest content's
          // min-content, an unbroken line or the untruncated title. A
          // container, so a document can ask for room beside it. The title
          // row sits as far above the body as below the popup's top. The
          // popup is the chrome, as the workspace is, so the body is a pane
          // on it.
          "isolate @container/preview grid-cols-[minmax(0,1fr)] gap-2 panel-surface-background transition-none",
          fullscreen
            ? "top-0 left-0 h-dvh max-w-none translate-x-0 translate-y-0 grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-none shadow-none sm:max-w-none"
            : cn(
                // An `auto` row would grow the popup to a tall document,
                // making it a second scroller around the reader's.
                "max-h-[calc(100dvh-2rem)] grid-rows-[auto_minmax(0,1fr)] overflow-auto",
                width === undefined ? "sm:max-w-4xl" : "sm:max-w-none",
                // Centered by margins: a transform would keep the document in
                // a raster layer.
                height !== undefined &&
                  "top-4 right-0 left-0 mx-auto translate-x-0 translate-y-0",
              ),
        )}
        style={fullscreen ? undefined : { width, height }}
        data-leika-preview-fullscreen={fullscreen || undefined}
      >
        {/* One row in reading and tab order: the title takes what the
            controls leave, and Close comes last. Drawn out to 8px from the
            popup's edges, where a dialog's close sits. */}
        <div className="-mt-2 -mr-2 flex items-center gap-1">
          {/* Quiet like a GUI label: a caption for what the popup shows, not
              a heading competing with it. */}
          <DialogTitle
            className={cn(guiLabelClassName, "min-w-0 flex-1 truncate text-sm")}
            title={title}
          >
            {title}
          </DialogTitle>
          {corners}
          <PreviewCorner
            hint={fullscreen ? "Exit full window" : "Fill the window"}
            aria-label="Full window"
            aria-pressed={fullscreen}
            onClick={() => setFullscreen(!fullscreen)}
          >
            {fullscreen ? <MinimizeIcon /> : <MaximizeIcon />}
          </PreviewCorner>
          <DialogPrimitive.Close
            render={<Button variant="ghost" size="icon-sm" />}
          >
            <XIcon />
            <span className="sr-only">Close</span>
          </DialogPrimitive.Close>
        </div>
        {/* A plain block: full-window it gives the media and frame a height
            to fill, where a grid sized its row to the media. Drawn as a pane
            is, with its contents clipped to its corners; clipped rather than
            hidden, so media taller than the window still scrolls the popup. */}
        <div
          data-slot="preview-body"
          className={cn(
            "overflow-clip rounded-(--leika-pane-radius) panel-surface-card shadow-(--leika-pane-shadow)",
            fullscreen && "h-full",
          )}
        >
          {children}
        </div>
      </DialogContent>
    </Dialog>
  );
}
