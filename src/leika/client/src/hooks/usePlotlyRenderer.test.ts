import { afterEach, expect, it, vi } from "vitest";

import type { PlotlyRenderRequest } from "./usePlotlyRenderer";

/** Enough of an HTMLDivElement for the renderer: it swaps children, and
 * asks whether the element is rendered, and its size. */
function fakeElement() {
  const element = {
    width: 100,
    children: [] as unknown[],
    getClientRects: () => (element.width > 0 ? [{}] : []),
    getBoundingClientRect: () => ({ width: element.width, height: 0 }),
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

type Script = { src: string; onload(): void; onerror(): void };

/** A fresh module, so the runtime has not loaded yet. The scripts it adds to
 * the page wait in `scripts` for a test to load them. */
async function load() {
  vi.resetModules();
  const scripts: Script[] = [];
  vi.stubGlobal("document", {
    createElement: fakeElement,
    head: { append: (script: Script) => scripts.push(script) },
  });
  vi.stubGlobal("window", {});
  return { ...(await import("./usePlotlyRenderer")), scripts };
}

/** A Plotly whose `react()` calls settle only when a test says so. */
function fakePlotly() {
  const renders: (PromiseWithResolvers<void> & { node: unknown })[] = [];
  const plotly = {
    react: vi.fn((node: unknown) => {
      renders.push({ node, ...Promise.withResolvers<void>() });
      return renders.at(-1)!.promise;
    }),
    purge: vi.fn(),
  };
  return { plotly, renders };
}

/** Run a script the page added, as if it had loaded and installed `plotly`. */
function install(script: Script, plotly: object) {
  vi.stubGlobal("window", { Plotly: plotly });
  script.onload();
}

/** A module whose runtime loads as soon as a plot asks for it. */
async function loadWithRuntime() {
  const module = await load();
  const { plotly, renders } = fakePlotly();
  module.setPlotlyRuntimeUrl("ws://leika.test", "/leika-assets/plotly.js");
  vi.stubGlobal("document", {
    createElement: fakeElement,
    head: { append: (script: Script) => install(script, plotly) },
  });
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

it("draws a plot hidden with its container once it shows, unless cancelled", async () => {
  const { renderPlotly, plotly } = await loadWithRuntime();
  const resized: ResizeObserverCallback[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: ResizeObserverCallback) {
        resized.push(callback);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const show = (root: ReturnType<typeof fakeElement>) => {
    root.width = 100;
    const borderBoxSize = [{ inlineSize: 100, blockSize: 0 }];
    resized.at(-1)!([{ target: root, borderBoxSize }] as never, null!);
  };
  const hidden = () => Object.assign(fakeElement(), { width: 0 });

  const root = hidden();
  renderPlotly(asDiv(root), { current: null }, request(), vi.fn());
  await flush();
  expect(plotly.react).not.toHaveBeenCalled();
  show(root);
  expect(plotly.react).toHaveBeenCalledTimes(1);

  const cancelled = hidden();
  const cancel = renderPlotly(
    asDiv(cancelled),
    { current: null },
    request(),
    vi.fn(),
  );
  await flush();
  cancel();
  show(cancelled);
  expect(plotly.react).toHaveBeenCalledTimes(1);
});

it("loads Plotly once, from the server's root, when the first plot draws", async () => {
  const { setPlotlyRuntimeUrl, renderPlotly, scripts } = await load();
  const { plotly } = fakePlotly();
  setPlotlyRuntimeUrl("wss://lab.test/user/proxy/8080", "/leika-assets/p.js");
  await flush();
  expect(scripts).toEqual([]);

  const roots = [fakeElement(), fakeElement()];
  for (const root of roots)
    renderPlotly(asDiv(root), { current: null }, request(), vi.fn());
  await flush();
  expect(scripts.map((script) => script.src)).toEqual([
    "https://lab.test/user/proxy/8080/leika-assets/p.js",
  ]);
  install(scripts[0], plotly);
  await flush();
  expect(plotly.react).toHaveBeenCalledTimes(2);

  // A reconnect names the script again, and later plots reuse the load.
  setPlotlyRuntimeUrl("wss://lab.test/user/proxy/8080", "/leika-assets/p.js");
  renderPlotly(asDiv(fakeElement()), { current: null }, request(), vi.fn());
  await flush();
  expect(scripts).toHaveLength(1);
  expect(plotly.react).toHaveBeenCalledTimes(3);
});

it("reports a failed load at once, and the next plot loads it again", async () => {
  const { setPlotlyRuntimeUrl, renderPlotly, scripts } = await load();
  const { plotly } = fakePlotly();
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  setPlotlyRuntimeUrl("ws://leika.test", "/leika-assets/p.js");
  const setFailure = vi.fn();
  const current = request();
  renderPlotly(asDiv(fakeElement()), { current: null }, current, setFailure);
  await flush();
  scripts[0].onerror();
  await flush();
  expect(setFailure).toHaveBeenCalledExactlyOnceWith({
    request: current,
    message: "Plotly failed to load. See the browser console for details.",
  });

  const root = fakeElement();
  renderPlotly(asDiv(root), { current: null }, current, setFailure);
  await flush();
  expect(scripts).toHaveLength(2);
  install(scripts[1], plotly);
  await flush();
  expect(root.children).toHaveLength(1);
  expect(setFailure).toHaveBeenLastCalledWith(null);
});

it("reports a runtime missing after 10 s, then renders once it loads", async () => {
  const { setPlotlyRuntimeUrl, renderPlotly, scripts } = await load();
  const { plotly } = fakePlotly();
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
  setPlotlyRuntimeUrl("ws://leika.test", "/leika-assets/p.js");
  await flush();
  expect(root.children).toHaveLength(0);
  install(scripts[0], plotly);
  await flush();
  expect(root.children).toHaveLength(1);
  expect(setFailure).toHaveBeenLastCalledWith(null);
});
