import * as React from "react";

import { serverUrl } from "../SearchParamsUtils";
import type { PlotlyFigure } from "../viewport/plotlyPayload";
import { observeElementSize } from "./useElementSize";

type Plotly = {
  react(node: HTMLElement, ...figure: unknown[]): unknown;
  purge(node: HTMLElement): void;
};

const installedPlotly = () => (window as unknown as { Plotly?: Plotly }).Plotly;
// The server names Plotly's script; the first plot drawn loads it.
const runtimeUrl = Promise.withResolvers<string>();
let runtime: Promise<Plotly> | null = null;

/** Note where the server at `server`, a websocket URL, serves Plotly's script.
 * A reconnect names it again; the page keeps the first. */
export function setPlotlyRuntimeUrl(server: string, path: string): void {
  runtimeUrl.resolve(serverUrl(server, path));
}

/** Plotly's runtime, loading it on the first call; a failed load is retried
 * by the next. */
function loadPlotly(): Promise<Plotly> {
  runtime ??= runtimeUrl.promise
    .then(
      (url) =>
        new Promise<Plotly>((resolve, reject) => {
          const script = document.createElement("script");
          script.src = url;
          script.onload = () => {
            const plotly = installedPlotly();
            if (plotly === undefined) reject(new Error(`${url} has no Plotly`));
            else resolve(plotly);
          };
          script.onerror = () => reject(new Error(`${url} failed to load`));
          document.head.append(script);
        }),
    )
    .catch((error: unknown) => {
      runtime = null;
      throw error;
    });
  return runtime;
}

export type PlotlyRenderRequest = {
  figure: PlotlyFigure;
  layout: Record<string, unknown>;
  /** Called with the node Plotly drew in once the request has drawn. */
  onDraw?: (node: HTMLDivElement) => void;
};
type Failure = { request: PlotlyRenderRequest; message: string };
/** The child node Plotly draws in, whether a `react()` on it is unsettled, and
 * the draw of the latest request that waits for it. */
type PlotlyHost = {
  node: HTMLDivElement;
  plotly: Plotly;
  pending: boolean;
  waiting: (() => void) | null;
};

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

/** Render `request` into the root's Plotly child once the runtime has loaded
 * and the root is rendered: a plot hidden with its container, as in a
 * collapsed folder, draws once it shows, since Plotly lays text out by
 * measuring it. Plotly cannot cancel a render, so a request made while one is
 * unsettled waits for it, and only the latest waiting request draws. Returns
 * the effect cleanup, after which the render neither draws nor reports a
 * failure. */
export function renderPlotly(
  root: HTMLDivElement,
  host: { current: PlotlyHost | null },
  request: PlotlyRenderRequest,
  setFailure: (failure: Failure | null) => void,
): () => void {
  let current = true;
  let stopWaiting = () => {};
  const loadFailed = () =>
    setFailure({
      request,
      message: "Plotly failed to load. See the browser console for details.",
    });
  const loadTimeout = setTimeout(() => {
    console.error("Plotly's script has not arrived from the server in 10 s.");
    loadFailed();
  }, 10_000);
  void loadPlotly().then(drawWith, (error: unknown) => {
    clearTimeout(loadTimeout);
    if (!current) return;
    console.error("Plotly failed to load:", error);
    loadFailed();
  });
  function drawWith(plotly: Plotly): void {
    clearTimeout(loadTimeout);
    if (!current) return;
    setFailure(null);
    if (root.getClientRects().length === 0) {
      // The size can come at once, before `stopWaiting` is set.
      let subscribed = false;
      let sized = false;
      const draw = () => {
        stopWaiting();
        drawWith(plotly);
      };
      stopWaiting = observeElementSize(root, ({ width }) => {
        if (width === 0 || sized) return;
        sized = true;
        if (subscribed) draw();
      });
      subscribed = true;
      if (sized) draw();
      return;
    }
    if (host.current === null) {
      host.current = {
        node: document.createElement("div"),
        plotly,
        pending: false,
        waiting: null,
      };
      root.replaceChildren(host.current.node);
    }
    const target = host.current;
    const draw = () => {
      if (!current) return;
      target.pending = true;
      const { data, config } = request.figure;
      void Promise.try(() =>
        plotly.react(target.node, data, request.layout, config),
      )
        .then(() => {
          if (current) request.onDraw?.(target.node);
        })
        .catch((error: unknown) => {
          purge(target);
          if (!current) return;
          console.error("Plotly render failed:", error);
          setFailure({
            request,
            message:
              "Plotly failed to render. See the browser console for details.",
          });
        })
        .finally(() => {
          target.pending = false;
          // Unmounted meanwhile: the render may have drawn on the detached node.
          if (host.current !== target) {
            purge(target);
            return;
          }
          const next = target.waiting;
          target.waiting = null;
          next?.();
        });
    };
    if (target.pending) target.waiting = draw;
    else draw();
  }
  return () => {
    current = false;
    clearTimeout(loadTimeout);
    stopWaiting();
  };
}

/** Own one imperative Plotly host, reporting failures as `message`. While not
 * `ready` (no room to lay a plot out) the last plot stays; unmount purges it. */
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
