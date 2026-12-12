import { afterEach, expect, it, vi } from "vitest";

import type { PlotlyRenderRequest } from "./usePlotlyRenderer";

/** Enough of an HTMLDivElement for the renderer: it only swaps children. */
function fakeElement() {
  const element = {
    children: [] as unknown[],
    classList: { remove: () => undefined },
    replaceChildren: (...children: unknown[]) => {
      element.children = children;
    },
  };
  return element;
}
const asDiv = (element: object) => element as HTMLDivElement;
const request = (): PlotlyRenderRequest => ({
  figure: { data: [], layout: {}, config: {} },
  layout: {},
});
const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

/** A fresh module, so the runtime has not loaded yet. */
async function load() {
  vi.resetModules();
  vi.stubGlobal("document", { createElement: fakeElement });
  vi.stubGlobal("window", {});
  return import("./usePlotlyRenderer");
}

/** Install a Plotly whose `react()` calls settle only when a test says so. */
async function loadWithRuntime() {
  const module = await load();
  const renders: (PromiseWithResolvers<void> & { node: unknown })[] = [];
  const plotly = {
    react: vi.fn((node: unknown) => {
      renders.push({ node, ...Promise.withResolvers<void>() });
      return renders.at(-1)!.promise;
    }),
    purge: vi.fn(),
  };
  vi.stubGlobal("window", { Plotly: plotly });
  // A replay after a reconnect must not rerun the script.
  module.runPlotlyBootstrap("throw new Error('ran again');");
  return { ...module, plotly, renders };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("holds requests made during a render, then draws the latest on its node", async () => {
  const { renderPlotly, plotly, renders } = await loadWithRuntime();
  const root = fakeElement();
  const host = { current: null };
  const setFailure = vi.fn();
  const render = async (next: PlotlyRenderRequest) => {
    const cancel = renderPlotly(asDiv(root), host, next, setFailure);
    await flush();
    return cancel;
  };

  (await render(request()))();
  (await render(request()))();
  const latest = { ...request(), layout: { latest: true } };
  const cancelLatest = await render(latest);
  expect(plotly.react).toHaveBeenCalledTimes(1);

  renders[0].resolve();
  await flush();
  expect(plotly.react).toHaveBeenCalledTimes(2);
  expect(plotly.react).toHaveBeenLastCalledWith(
    renders[0].node,
    [],
    latest.layout,
    {},
  );
  expect(renders[1].node).toBe(renders[0].node);
  expect(root.children).toEqual([renders[0].node]);
  renders[1].resolve();
  await flush();
  expect(plotly.purge).not.toHaveBeenCalled();
  expect(setFailure.mock.calls).toEqual([[null], [null], [null]]);

  // A request cancelled while it waits never draws.
  cancelLatest();
  const cancelWaiting = await render(request());
  (await render(request()))();
  cancelWaiting();
  renders[2].resolve();
  await flush();
  expect(plotly.react).toHaveBeenCalledTimes(3);
});

it("purges a plot whose render settles after the plot is gone", async () => {
  const { renderPlotly, plotly, renders } = await loadWithRuntime();
  const host = {
    current: null as Parameters<typeof renderPlotly>[1]["current"],
  };
  const cancel = renderPlotly(asDiv(fakeElement()), host, request(), vi.fn());
  await flush();
  cancel();
  host.current = null;
  renders[0].resolve();
  await flush();
  expect(plotly.purge).toHaveBeenCalledWith(renders[0].node);
});

it("hands a drawn plot's node to its request, unless the draw failed or was cancelled", async () => {
  const { renderPlotly, plotly, renders } = await loadWithRuntime();
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const host = {
    current: null as Parameters<typeof renderPlotly>[1]["current"],
  };
  const root = asDiv(fakeElement());
  const drawn = { ...request(), onDraw: vi.fn() };
  renderPlotly(root, host, drawn, vi.fn());
  await flush();
  expect(drawn.onDraw).not.toHaveBeenCalled();
  renders[0].resolve();
  await flush();
  expect(drawn.onDraw).toHaveBeenCalledExactlyOnceWith(renders[0].node);

  const failed = { ...request(), onDraw: vi.fn() };
  renderPlotly(root, host, failed, vi.fn());
  await flush();
  renders[1].reject(new Error("bad figure"));
  await flush();
  const cancelled = { ...request(), onDraw: vi.fn() };
  const cancel = renderPlotly(root, host, cancelled, vi.fn());
  await flush();
  cancel();
  renders[2].resolve();
  await flush();
  expect(plotly.react).toHaveBeenCalledTimes(3);
  expect(failed.onDraw).not.toHaveBeenCalled();
  expect(cancelled.onDraw).not.toHaveBeenCalled();
});

it("reports a failure of the current render", async () => {
  const { renderPlotly, plotly } = await loadWithRuntime();
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  plotly.react.mockImplementationOnce(() => {
    throw new Error("bad figure");
  });
  const setFailure = vi.fn();
  const current = request();

  renderPlotly(asDiv(fakeElement()), { current: null }, current, setFailure);
  await flush();

  expect(setFailure).toHaveBeenLastCalledWith({
    request: current,
    message: "Plotly failed to render. See the browser console for details.",
  });
});

it("reports a runtime missing after 10 s, then renders once a script installs it", async () => {
  const { runPlotlyBootstrap, renderPlotly } = await load();
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  vi.useFakeTimers();
  const root = fakeElement();
  const setFailure = vi.fn();
  const current = request();

  renderPlotly(asDiv(root), { current: null }, current, setFailure);
  vi.advanceTimersByTime(9_999);
  expect(setFailure).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(setFailure).toHaveBeenCalledExactlyOnceWith({
    request: current,
    message: "Plotly failed to load. See the browser console for details.",
  });

  vi.useRealTimers();
  runPlotlyBootstrap("window.other = true;");
  await flush();
  expect(root.children).toHaveLength(0);
  runPlotlyBootstrap("window.Plotly = { react() {}, purge() {} };");
  await flush();
  expect(root.children).toHaveLength(1);
  expect(setFailure).toHaveBeenLastCalledWith(null);
});
