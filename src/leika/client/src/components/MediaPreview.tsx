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
import { HintTooltip } from "./common";
import { usePreviewFullscreen } from "./previewFlags";

/** The hover-revealed control that opens a media element's preview. Focus
 * and coarse pointers (which never hover) reveal it too. The positioned
 * ancestor carries `group/media`. */
function ExpandButton({
  subject,
  accessibleLabel,
  onExpand,
}: {
  /** Lowercase; completes "Expand ___". */
  subject: string;
  /** A more specific accessible name for repeated controls. */
  accessibleLabel?: string;
  onExpand: () => void;
}) {
  const label = `Expand ${subject}`;
  return (
    <HintTooltip hint={label}>
      <Button
        variant="secondary"
        size="icon-sm"
        // 24px, a GUI row's height; `icon-xs` would also shrink the glyph.
        // Bottom-right, away from titles and legends.
        className="absolute right-2 bottom-2 size-6 opacity-0 group-hover/media:opacity-100 focus-visible:opacity-100 pointer-coarse:opacity-100"
        onClick={onExpand}
        aria-label={accessibleLabel ?? label}
      >
        <Maximize2Icon />
      </Button>
    </HintTooltip>
  );
}

/** {@link MediaSurface} on a block `span`, for images inside a Markdown
 * paragraph or link, where a `div` is invalid. Block, because Tailwind's base
 * already makes a bare image block-level. */
export function InlineMediaSurface({
  subject,
  accessibleLabel,
  onExpand,
  children,
}: {
  subject: string;
  accessibleLabel: string;
  onExpand: () => void;
  children: React.ReactNode;
}) {
  return (
    <span
      className="group/media relative block w-fit max-w-full"
      data-leika-inline-media
    >
      {children}
      <ExpandButton
        subject={subject}
        accessibleLabel={accessibleLabel}
        onExpand={onExpand}
      />
    </span>
  );
}

/** A media element with its expand control. Without `onExpand` (the copy
 * inside the preview) there is no control. */
export function MediaSurface({
  subject,
  className,
  ref,
  onExpand,
  children,
}: {
  subject: string;
  className?: string;
  /** The media's measurable box. */
  ref?: React.Ref<HTMLDivElement>;
  onExpand?: () => void;
  children: React.ReactNode;
}) {
  return (
    <div ref={ref} className={cn("group/media relative", className)}>
      {children}
      {onExpand === undefined ? null : (
        <ExpandButton subject={subject} onExpand={onExpand} />
      )}
    </div>
  );
}

/** An icon button in the preview's top-right row. `offset` is its `right-*`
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

/** The popup media opens in, at the width its caller asks for (see
 * `mediaPreviewWidth`), or the whole window once the reader asks for that;
 * that choice is remembered against `rememberAs`.
 *
 * Focus lands on the popup itself rather than its first button: focusing a
 * tooltipped corner control under keyboard modality opens its tooltip, which
 * then swallows the Escape meant for the dialog. Focus is not returned on
 * close, which would draw an unasked-for ring (and tooltip) on the opener. */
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
  /** What "fill the window" is remembered for: a source or pane uuid, or a
   * file's name. */
  rememberAs: string;
  /** CSS width. Defaults to the stock 4xl content width. */
  width?: string;
  /** CSS height. Given, the body takes the room left below the title, which
   * a scrolling document needs; left out, the popup fits its contents. */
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
        // live Plotly canvases makes those layers part of every opening frame.
        presentation="viewer"
        className={cn(
          // `transition-none`: with the default `all`, resizes (the measured
          // width replacing the floor, going full-window) half-interpolated,
          // sliding some properties and snapping others.
          "isolate transition-none",
          fullscreen
            ? "top-0 left-0 h-dvh max-w-none translate-x-0 translate-y-0 grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-none shadow-none ring-0 sm:max-w-none"
            : cn(
                // The second row is `minmax(0,1fr)`, not `auto`: an `auto` row
                // grows the popup to a tall document, making the popup a second
                // scroller around the reader's.
                "max-h-[calc(100dvh-2rem)] grid-rows-[auto_minmax(0,1fr)] overflow-auto",
                width === undefined ? "sm:max-w-4xl" : "sm:max-w-none",
                // A fixed-height reader is centred with margins rather than a
                // transform, which would keep the document in a raster layer.
                height !== undefined &&
                  "top-4 right-0 left-0 mx-auto translate-x-0 translate-y-0",
              ),
        )}
        style={fullscreen ? undefined : { width, height }}
        data-preview-fullscreen={fullscreen ? "true" : undefined}
      >
        <DialogHeader>
          <DialogTitle className="text-sm">{title}</DialogTitle>
        </DialogHeader>
        <PreviewCorner
          hint={fullscreen ? "Exit full window" : "Fill the window"}
          offset="right-10"
          onClick={() => setFullscreen(!fullscreen)}
          aria-pressed={fullscreen}
          data-leika-preview-fullscreen
        >
          {fullscreen ? <MinimizeIcon /> : <MaximizeIcon />}
        </PreviewCorner>
        {/* A plain block: full-window it gives the media and document frame a
            height to fill. As a grid it sized its row to the media, and
            windowed `min-h-0` here let the popup grow a second scrollbar. */}
        <div className={cn(fullscreen && "h-full")}>{children}</div>
      </DialogContent>
    </Dialog>
  );
}
