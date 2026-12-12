import type { ColorScheme } from "../hooks/useColorScheme";

export interface PlotlyFigure {
  data: unknown;
  layout: Record<string, unknown>;
  config: Record<string, unknown>;
}

type Template = {
  layout?: {
    margin?: Record<string, unknown>;
    title?: Record<string, unknown>;
  };
};

/** Plotly.react inputs from the server's figure and theme-template JSON. A
 * figure without its own template takes the one for the viewer's color
 * scheme, which, given `topMargin`, keeps that much room above the figure's
 * title and plot. The UI revision is pinned so zoom and pan survive updates,
 * and the mode bar leaves out Plotly's logo unless the config asks for it. */
export function plotlyFigure(
  figureJson: string,
  themeTemplatesJson: string,
  colorScheme: ColorScheme,
  topMargin?: number,
): PlotlyFigure {
  const {
    data,
    layout = {},
    config,
  } = JSON.parse(figureJson) as Partial<PlotlyFigure>;
  const templates = JSON.parse(themeTemplatesJson) as Record<
    ColorScheme,
    Template
  >;
  let theme = templates[colorScheme];
  if (topMargin !== undefined)
    theme = {
      ...theme,
      layout: {
        ...theme.layout,
        margin: { ...theme.layout?.margin, t: topMargin },
        // A title sits below that room and deepens the margin to fit.
        title: {
          ...theme.layout?.title,
          automargin: true,
          pad: { t: topMargin },
        },
      },
    };
  return {
    data,
    layout: {
      ...layout,
      template: layout.template ?? theme,
      uirevision: "true",
    },
    config: { displaylogo: false, ...config },
  };
}
