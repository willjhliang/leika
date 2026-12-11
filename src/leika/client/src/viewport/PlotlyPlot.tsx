import React from "react";
import { usePlotlyRenderer } from "../hooks/usePlotlyRenderer";
import { useColorScheme } from "../hooks/useColorScheme";
import { useElementSize } from "../hooks/useElementSize";
import { cn } from "../lib/utils";
import { plotlyFigure } from "./plotlyPayload";

/** A Plotly figure filling its box's width, and its height, or `width /
 * aspect` when `aspect` is given. A plot that fails to load or render shows
 * a status line instead; the failed plot is already purged beneath it. */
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
  const { ref, width, height: boxHeight } = useElementSize();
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
    <div ref={ref} className={cn("relative", className)}>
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
