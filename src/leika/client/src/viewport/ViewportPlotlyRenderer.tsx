import React from "react";
import { usePlotlyRenderer } from "../hooks/usePlotlyRenderer";
import { useColorScheme } from "../hooks/useColorScheme";
import { useElementSize } from "../hooks/useElementSize";
import { plotlyFigure } from "./plotlyPayload";
import type { ViewportPlotlyPane } from "./ViewportState";

/** An interactive Plotly figure sized to its pane. */
export function ViewportPlotlyRenderer({ pane }: { pane: ViewportPlotlyPane }) {
  const { ref, width, height } = useElementSize();
  // A figure without its own template follows the viewer's color scheme.
  const colorScheme = useColorScheme();
  const figure = React.useMemo(
    () =>
      plotlyFigure(
        pane.props._plotly_json_str,
        pane.props._theme_templates,
        colorScheme,
      ),
    [pane.props._plotly_json_str, pane.props._theme_templates, colorScheme],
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
    <div ref={ref} className="absolute inset-0 overflow-hidden bg-card">
      <div ref={plotRef} />
      {message === null ? null : (
        <div
          role="status"
          className="absolute inset-0 z-1 flex items-center justify-center bg-card text-sm text-muted-foreground"
        >
          {message}
        </div>
      )}
    </div>
  );
}
