import React from "react";
import { usePlotlyRenderer } from "../hooks/usePlotlyRenderer";
import { useColorScheme } from "../hooks/useColorScheme";
import { useElementSize } from "../hooks/useElementSize";
import { cn } from "../lib/utils";
import { plotlyFigure } from "./plotlyPayload";

/** How long a box must hold a size before the plot lays out to it, as in
 * Plotly's own resize handling. */
const SETTLE_MS = 100;

/** A Plotly figure filling its box's width, and its height, or `width /
 * aspect` when `aspect` is given, which the box reserves before it is
 * measured. A resize after a quiet spell lays the plot out at once; a run of
 * them, such as a drag, lays it out once they settle, the plot keeping its
 * size meanwhile. A plot that fails to load or render shows a status line
 * instead; the failed plot is already purged beneath it. */
export const PlotlyPlot = React.memo(function PlotlyPlot({
  figureJson,
  themeTemplates,
  aspect,
  className,
}: {
  figureJson: string;
  themeTemplates: string;
  aspect?: number;
  className?: string;
}) {
  const box = useElementSize();
  const { width, height: boxHeight } = useSettledSize(box.width, box.height);
  const height = aspect === undefined ? boxHeight : width / aspect;
  const colorScheme = useColorScheme();
  const figure = React.useMemo(
    () => plotlyFigure(figureJson, themeTemplates, colorScheme),
    [figureJson, themeTemplates, colorScheme],
  );
  const request = React.useMemo(
    () => ({
      figure,
      layout: { ...figure.layout, width, height, autosize: false },
    }),
    [figure, width, height],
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
