import * as React from "react";

import type { PlotlyFigure } from "../viewport/plotlyPayload";

type Plotly = {
  react(node: HTMLElement, ...figure: unknown[]): unknown;
  purge(node: HTMLElement): void;
};

// Plotly arrives as a script the server sends, so renderers wait on this.
const runtime = Promise.withResolvers<Plotly>();
const installedPlotly = () => (window as unknown as { Plotly?: Plotly }).Plotly;

/** Run the server's Plotly script unless a reconnect replay finds it installed. */
export function runPlotlyBootstrap(source: string): void {
  if (installedPlotly() === undefined) new Function(source)();
  const plotly = installedPlotly();
  if (plotly !== undefined) runtime.resolve(plotly);
}

export type PlotlyRenderRequest = {
  figure: PlotlyFigure;
  layout: Record<string, unknown>;
};
type Failure = { request: PlotlyRenderRequest; message: string };
/** The child node Plotly draws in, and whether a `react()` on it is unsettled. */
type PlotlyHost = { node: HTMLDivElement; plotly: Plotly; pending: boolean };

function purge({ node, plotly }: PlotlyHost): void {
  try {
    plotly.purge(node);
  } catch (error) {
    console.error("Plotly cleanup failed:", error);
  }
  node.replaceChildren();
  // purge() leaves this marker in some browsers, so a failed plot would
  // still look like a live one.
  node.classList.remove("js-plotly-plot");
}

/** Render `request` into the root's Plotly child once the runtime has loaded.
 * Returns the effect cleanup, after which the render reports no failure. */
export function renderPlotly(
  root: HTMLDivElement,
  host: { current: PlotlyHost | null },
  request: PlotlyRenderRequest,
  setFailure: (failure: Failure | null) => void,
): () => void {
  let current = true;
  const loadTimeout = setTimeout(
    () => setFailure({ request, message: "Plotly failed to load." }),
    10_000,
  );
  void runtime.promise.then((plotly) => {
    clearTimeout(loadTimeout);
    if (!current) return;
    setFailure(null);
    // Plotly cannot cancel a render, so a pending one keeps its node, detached
    // and purged, while this render draws on a fresh node.
    if (host.current === null || host.current.pending) {
      if (host.current !== null) purge(host.current);
      host.current = {
        node: document.createElement("div"),
        plotly,
        pending: false,
      };
      root.replaceChildren(host.current.node);
    }
    const target = host.current;
    target.pending = true;
    const { data, config } = request.figure;
    void Promise.try(() =>
      plotly.react(target.node, data, request.layout, config),
    )
      .catch((error: unknown) => {
        purge(target);
        if (!current) return;
        console.error("Plotly render failed:", error);
        setFailure({ request, message: "Plotly failed to render." });
      })
      .finally(() => {
        target.pending = false;
        // A superseded render may have drawn on its detached node until now.
        if (host.current !== target) purge(target);
      });
  });
  return () => {
    current = false;
    clearTimeout(loadTimeout);
  };
}

/** Own one imperative Plotly host, reporting failures as `message`. While not
 * `ready` (no size to give Plotly) the last plot stays; unmount purges it. */
export function usePlotlyRenderer({
  request,
  ready,
}: {
  request: PlotlyRenderRequest;
  ready: boolean;
}) {
  // React owns the root and Plotly its one child, so React never reconciles
  // DOM that a superseded render still mutates.
  const plotRef = React.useRef<HTMLDivElement>(null);
  const host = React.useRef<PlotlyHost | null>(null);
  const [failure, setFailure] = React.useState<Failure | null>(null);

  React.useEffect(() => {
    if (plotRef.current === null || !ready) return;
    return renderPlotly(plotRef.current, host, request, setFailure);
  }, [request, ready]);

  React.useEffect(
    () => () => {
      if (host.current !== null) purge(host.current);
      host.current = null;
    },
    [],
  );

  const message = failure?.request === request ? failure.message : null;
  return { plotRef, message };
}
