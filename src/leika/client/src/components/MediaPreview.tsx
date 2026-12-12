import { Maximize2Icon, MaximizeIcon, MinimizeIcon } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { RAISED_CONTROL_CLASS } from "../ControlPanel/headerControl";
import { HintTooltip } from "./common";
import { guiLabelClassName } from "./guiLabelStyles";
import { usePreviewFullscreen } from "./previewFlags";

/** Media with a control that opens its preview, which the media reveals. No
 * `onExpand`, no control. `inline` draws it on a block `span`, valid inside a
 * Markdown paragraph or link. */
export function MediaSurface({
  subject,
  accessibleLabel,
  inline = false,
  className,
  ref,
  onExpand,
  children,
}: {
  /** Lowercase; completes "Expand ___". */
  subject: string;
  /** A more specific accessible name for repeated controls. */
  accessibleLabel?: string;
  inline?: boolean;
  className?: string;
  /** The media's measurable box. */
  ref?: React.Ref<HTMLDivElement>;
  onExpand?: () => void;
  children: React.ReactNode;
}) {
  const label = `Expand ${subject}`;
  const expand = onExpand !== undefined && (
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
  );
  return inline ? (
    <span
      className="relative block w-fit max-w-full"
      data-leika-inline-media
      data-leika-reveal-region
    >
      {children}
      {expand}
    </span>
  ) : (
    <div
      ref={ref}
      className={cn("relative", className)}
      data-leika-reveal-region
    >
      {children}
      {expand}
    </div>
  );
}

/** An icon button in the preview's top-right row; `offset` is its `right-*`
 * class, one 2rem step in from the close per control. */
export function PreviewCorner({
  hint,
  offset,
  ...props
}: React.ComponentProps<typeof Button> & { hint: string; offset: string }) {
  return (
    <HintTooltip hint={hint}>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={hint}
        {...props}
        className={cn("absolute top-2", offset)}
      />
    </HintTooltip>
  );
}

/** The popup media opens in, at the width its caller asks for, or the whole
 * window once the reader asks, remembered against `rememberAs` (a source or
 * pane uuid, or a file's name). A `height` makes the body take the room left
 * below the title, which a scrolling document needs.
 *
 * The popup itself takes focus: a focused tooltipped corner would open its
 * tooltip, which swallows the Escape meant for the dialog. Focus is not
 * returned on close, which would draw a ring and tooltip on the opener. */
export function MediaPreview({
  open,
  onOpenChange,
  title,
  rememberAs,
  width,
  height,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  rememberAs: string;
  width?: string;
  height?: string;
  children: React.ReactNode;
}) {
  const popupRef = React.useRef<HTMLDivElement | null>(null);
  const [fullscreen, setFullscreen] = usePreviewFullscreen(rememberAs);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        ref={popupRef}
        initialFocus={popupRef}
        finalFocus={false}
        // Opaque from the first frame: animating a near-viewport surface over
        // live Plotly canvases makes them part of every opening frame.
        presentation="viewer"
        className={cn(
          // With the default `all`, resizes half-interpolated.
          "isolate transition-none",
          fullscreen
            ? "top-0 left-0 h-dvh max-w-none translate-x-0 translate-y-0 grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-none shadow-none ring-0 sm:max-w-none"
            : cn(
                // An `auto` row would grow the popup to a tall document,
                // making it a second scroller around the reader's.
                "max-h-[calc(100dvh-2rem)] grid-rows-[auto_minmax(0,1fr)] overflow-auto",
                width === undefined ? "sm:max-w-4xl" : "sm:max-w-none",
                // Centred by margins: a transform would keep the document in
                // a raster layer.
                height !== undefined &&
                  "top-4 right-0 left-0 mx-auto translate-x-0 translate-y-0",
              ),
        )}
        style={fullscreen ? undefined : { width, height }}
        data-leika-preview-fullscreen={fullscreen || undefined}
      >
        <DialogHeader>
          {/* Quiet like a GUI label: a caption for what the popup shows, not
              a heading competing with it. */}
          <DialogTitle className={cn(guiLabelClassName, "text-sm")}>
            {title}
          </DialogTitle>
        </DialogHeader>
        <PreviewCorner
          hint={fullscreen ? "Exit full window" : "Fill the window"}
          offset="right-10"
          onClick={() => setFullscreen(!fullscreen)}
          aria-pressed={fullscreen}
        >
          {fullscreen ? <MinimizeIcon /> : <MaximizeIcon />}
        </PreviewCorner>
        {/* A plain block: full-window it gives the media and frame a height
            to fill, where a grid sized its row to the media. */}
        <div className={cn(fullscreen && "h-full")}>{children}</div>
      </DialogContent>
    </Dialog>
  );
}
