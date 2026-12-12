import React from "react";
import { usePlotlyRenderer } from "../hooks/usePlotlyRenderer";
import { useColorScheme } from "../hooks/useColorScheme";
import { useElementSize } from "../hooks/useElementSize";
import { cn } from "../lib/utils";
import { plotlyFigure } from "./plotlyPayload";

/** How long a box must hold a size before the plot lays out to it, as in
 * Plotly's own resize handling. */
const SETTLE_MS = 100;

/** A pane figure's least top margin: room for the pane's title row and a
 * one-row mode bar below it (index.css), 63px in the comfortable style, with
 * a gap before the plot. */
const PANE_TOP_MARGIN = 68;
const MODE_BAR_GAP = 4;

/** How far below the top of the plot drawn in `node` its mode bar reaches,
 * in whole pixels. */
function modeBarBottom(node: HTMLElement) {
  const bar = node.querySelector(".modebar");
  if (bar === null) return 0;
  const { top } = node.getBoundingClientRect();
  return Math.ceil(bar.getBoundingClientRect().bottom - top);
}

/** A Plotly figure filling its box's width, and its height, or `width /
 * aspect` when `aspect` is given, which the box reserves before it is
 * measured. A resize after a quiet spell lays the plot out at once; a run of
 * them, such as a drag, lays it out once they settle, the plot keeping its
 * size meanwhile. A plot that fails to load or render shows a status line
 * instead; the failed plot is already purged beneath it. `inPane`, a figure
 * that leaves its top margin to the viewer's template keeps the pane's title
 * row and mode bar above its title and plot, however many rows the bar wraps
 * to in a narrow pane. */
export const PlotlyPlot = React.memo(function PlotlyPlot({
  figureJson,
  themeTemplates,
  aspect,
  inPane = false,
  className,
}: {
  figureJson: string;
  themeTemplates: string;
  aspect?: number;
  inPane?: boolean;
  className?: string;
}) {
  const box = useElementSize();
  const { width, height: boxHeight } = useSettledSize(box.width, box.height);
  const height = aspect === undefined ? boxHeight : width / aspect;
  const colorScheme = useColorScheme();
  const [paneTop, setPaneTop] = React.useState(PANE_TOP_MARGIN);
  const topMargin = inPane ? paneTop : undefined;
  const figure = React.useMemo(
    () => plotlyFigure(figureJson, themeTemplates, colorScheme, topMargin),
    [figureJson, themeTemplates, colorScheme, topMargin],
  );
  const request = React.useMemo(
    () => ({
      figure,
      layout: { ...figure.layout, width, height, autosize: false },
      // A wrapped mode bar takes a deeper margin, and the plot draws again.
      onDraw: inPane
        ? (node: HTMLElement) =>
            setPaneTop(
              Math.max(PANE_TOP_MARGIN, modeBarBottom(node) + MODE_BAR_GAP),
            )
        : undefined,
    }),
    [figure, width, height, inPane],
  );
  const { plotRef, message } = usePlotlyRenderer({
    request,
    ready: width > 0 && height > 0,
  });
  return (
    <div
      ref={box.ref}
      className={cn("relative", className)}
      style={{ aspectRatio: aspect }}
    >
      <div ref={plotRef} style={{ minHeight: height || undefined }} />
      {message === null ? null : (
        <div
          role="status"
          className="absolute inset-0 z-10 flex items-center justify-center text-sm text-muted-foreground"
        >
          {message}
        </div>
      )}
    </div>
  );
});

/** A box's size, following it at once after a quiet spell, and otherwise
 * once the box has held a size for `SETTLE_MS`. A box with no width, such as
 * a hidden one, keeps the last size, since there is nothing to lay out. */
function useSettledSize(width: number, height: number) {
  const [settled, setSettled] = React.useState({ width, height });
  const lastChange = React.useRef(Number.NEGATIVE_INFINITY);
  React.useEffect(() => {
    if (width <= 0) return;
    const now = performance.now();
    const quiet = now - lastChange.current >= SETTLE_MS;
    lastChange.current = now;
    const settle = () =>
      setSettled((size) =>
        size.width === width && size.height === height
          ? size
          : { width, height },
      );
    if (quiet) {
      settle();
      return;
    }
    const timer = setTimeout(settle, SETTLE_MS);
    return () => clearTimeout(timer);
  }, [width, height]);
  return settled;
}
