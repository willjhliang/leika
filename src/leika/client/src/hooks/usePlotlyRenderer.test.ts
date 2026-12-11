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

it("keeps a superseded pending render off the newer plot", async () => {
  const { renderPlotly, plotly, renders } = await loadWithRuntime();
  const root = fakeElement();
  const host = { current: null };
  const setFailure = vi.fn();
  const render = async () => {
    const cancel = renderPlotly(asDiv(root), host, request(), setFailure);
    await flush();
    return cancel;
  };

  (await render())();
  const cancelNewer = await render();
  const [stale, newer] = renders;
  expect(newer.node).not.toBe(stale.node);
  expect(root.children).toEqual([newer.node]);

  stale.reject(new Error("superseded"));
  newer.resolve();
  await flush();
  expect(root.children).toEqual([newer.node]);
  expect(plotly.purge).toHaveBeenCalledWith(stale.node);
  expect(plotly.purge).not.toHaveBeenCalledWith(newer.node);
  expect(setFailure.mock.calls).toEqual([[null], [null]]);

  // Once the last render settled, an update reuses its node.
  cancelNewer();
  await render();
  expect(renders[2].node).toBe(newer.node);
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
    message: "Plotly failed to render.",
  });
});

it("reports a runtime missing after 10 s, then renders once a script installs it", async () => {
  const { runPlotlyBootstrap, renderPlotly } = await load();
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
    message: "Plotly failed to load.",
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
