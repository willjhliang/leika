import { describe, expect, it } from "vitest";

import { dropPane, layoutPaneIds } from "./layout";
import {
  activeViewportPageStorageKey,
  createViewportState,
  displayedViewportPage,
  displayedViewportPane,
  isViewportPageReady,
  paneNames,
  showsViewportPanes,
  type ViewportPageState,
  type ViewportPane,
  type ViewportPaneCreateMessage,
  type ViewportSession,
  type ViewportState,
  viewportLayoutStorageKey,
  zoomedViewportPaneId,
} from "./ViewportState";

const MAIN = "default";
const LAYOUT_KEY = viewportLayoutStorageKey("ws://server", "workspace", MAIN);

type Actions = ViewportSession["actions"];
type Message<T> = Extract<ViewportPaneCreateMessage, { type: T }>;

function memoryStorage() {
  const values = new Map<string, string>();
  return {
    values,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
  };
}

const image = (
  paneId: string,
  pageId = MAIN,
  props: Partial<Message<"ViewportImageMessage">["props"]> = {},
): Message<"ViewportImageMessage"> => ({
  type: "ViewportImageMessage",
  page_id: pageId,
  pane_id: paneId,
  props: {
    _data: new Uint8Array(0),
    _format: "png",
    title: paneId,
    visible: true,
    loading: false,
    fit: "fit",
    ...props,
  },
});

/** Pane `paneId`'s declaration: at `placement` of `relativeTo`, dividing its
 * share equally with `equalize`. */
const declare = (
  paneId: string,
  placement: Message<"ViewportPaneMessage">["placement"] = "right",
  relativeTo: string | null = null,
  equalize: string[] = [],
  visible = true,
): Message<"ViewportPaneMessage"> => ({
  type: "ViewportPaneMessage",
  page_id: MAIN,
  pane_id: paneId,
  placement,
  relative_to: relativeTo,
  equalize_group: equalize,
  props: { title: paneId, visible, loading: false },
});

/** A workspace whose finished catalog lists `pageIds`. */
function openPages(
  pageIds: readonly string[] = [MAIN],
  storage: ReturnType<typeof memoryStorage> | null = null,
  workspace = "workspace",
) {
  const { actions, store } = createViewportState(storage);
  actions.setPersistenceServer("ws://server");
  actions.setPersistenceWorkspace(workspace);
  for (const pageId of pageIds)
    actions.addPage(pageId, pageId, pageId === MAIN);
  actions.finishPageCatalog(pageIds);
  const state = store.get;
  return {
    actions,
    state,
    paneIds: (pageId = MAIN) => layoutPaneIds(state().pages[pageId].layout),
    pane: (paneId: string) => state().pages[MAIN].panes[paneId],
    /** What is on screen, and what is cached. */
    view: () => {
      const shown = displayedViewportPage(state());
      const panes = Object.keys(shown?.panes ?? {}).join(" ");
      return [
        `active ${state().activePageId}`,
        `showing ${shown?.pageId ?? "nothing"} [${panes}]`,
        `warm ${state().warmPage?.pageId ?? "none"}`,
        isViewportPageReady(state()) ? "ready" : "busy",
      ].join(", ");
    },
  };
}

/** Open `generation` of `pageId`, stream image panes into it and, unless
 * `finish` is false, complete it. */
function stream(
  actions: Actions,
  pageId: string,
  generation: number,
  paneIds: readonly string[] = [],
  finish = true,
): void {
  actions.beginPageSubscription(pageId, generation);
  actions.beginPageStream(pageId, generation);
  for (const paneId of paneIds) actions.addPane(image(paneId, pageId));
  if (finish) actions.finishPageStream(pageId, generation);
}

/** A workspace streaming its one page, not yet complete. */
function openStream() {
  const workspace = openPages();
  stream(workspace.actions, MAIN, 1, [], false);
  return workspace;
}

describe("panes", () => {
  it("lays out exactly the visible panes", () => {
    const { actions, paneIds } = openStream();
    actions.addPane(image("first"));
    actions.addPane(image("second"));
    expect(paneIds()).toEqual(["first", "second"]);
    actions.updatePane(MAIN, "second", { visible: false });
    expect(paneIds()).toEqual(["first"]);
    actions.updatePane(MAIN, "second", { visible: true });
    expect(paneIds()).toEqual(["first", "second"]);
    actions.removePane(MAIN, "first");
    actions.removePane(MAIN, "second");
    expect(paneIds()).toEqual([]);
  });

  it("updates and replaces content in place without touching the layout", () => {
    const { actions, state, pane } = openStream();
    const common = { title: "", visible: true, loading: false };
    actions.addPane(image("image"));
    actions.addPane({
      ...image("viser"),
      type: "ViewportViserMessage",
      props: { ...common, _url: "/viser/1/" },
    });
    actions.addPane({
      ...image("video"),
      type: "ViewportVideoMessage",
      props: {
        ...common,
        _url: "/task.mp4",
        autoplay: true,
        loop: true,
        muted: true,
        controls: true,
        sync_group: null,
        fps: null,
        fit: null,
      },
    });
    const layout = state().pages[MAIN].layout;
    const updates = {
      image: { title: "updated", fit: "fill", loading: "Indexing · 2k" },
      viser: { _url: "http://viser.example:9000" },
      video: { _url: "/other.mp4" },
    } as const;
    for (const [paneId, update] of Object.entries(updates)) {
      actions.updatePane(MAIN, paneId, update);
      expect(pane(paneId).props).toMatchObject(update);
    }
    // New content for a laid-out pane, the streaming path, too.
    actions.addPane(image("image"));
    expect(state().pages[MAIN].layout).toBe(layout);
  });

  it("replaces a pane's content kind in place, keeping a declared placement", () => {
    const { actions, state, pane } = openStream();
    actions.addPane(image("a"));
    // Only a declaration carries a placement.
    actions.addPane({
      type: "ViewportPaneMessage",
      page_id: MAIN,
      pane_id: "b",
      placement: "bottom",
      relative_to: "a",
      equalize_group: [],
      props: { title: "b", visible: true, loading: false },
    });
    actions.addPane(image("b"));
    const layout = state().pages[MAIN].layout;
    expect(layout.root).toMatchObject({ direction: "column" });
    const props = { title: "Preview", visible: true, loading: false };
    const empty = {
      ...image("a"),
      type: "ViewportEmptyMessage",
      props,
    } as const;
    actions.addPane(empty);
    expect(pane("a")).toEqual({ kind: "empty", paneId: "a", props });
    actions.addPane({
      ...image("a"),
      type: "ViewportViserMessage",
      props: { ...props, _url: "/viser/1/" },
    });
    expect(pane("a").kind).toBe("viser");
    // The old renderer's props do not linger.
    actions.addPane(empty);
    expect(pane("a")).not.toHaveProperty("props._url");
    expect(state().pages[MAIN].layout).toEqual(layout);
  });

  it("detaches retained image bytes from the websocket frame backing store", () => {
    const { actions, state, pane } = openStream();
    const frame = new ArrayBuffer(1024 * 1024);
    const oneByte = new Uint8Array(frame, 128, 1) as Uint8Array<ArrayBuffer>;
    actions.addPane(image("image", MAIN, { _data: oneByte }));
    const bytes = () => (pane("image").props as { _data: Uint8Array })._data;
    const first = bytes();
    expect(first).not.toBe(oneByte);
    expect(first.buffer.byteLength).toBe(1);

    actions.updatePane(MAIN, "image", { title: "renamed" });
    expect(bytes()).toBe(first);
    oneByte[0] = 99;
    expect(bytes()[0]).toBe(0);
    // An update that changes nothing keeps the page.
    const unchanged = state().pages[MAIN];
    actions.updatePane(MAIN, "image", { title: "renamed" });
    expect(state().pages[MAIN]).toBe(unchanged);

    actions.updatePane(MAIN, "image", { _data: oneByte });
    expect(bytes()).not.toBe(oneByte);
    expect(bytes().buffer.byteLength).toBe(1);
    oneByte[0] = 42;
    expect(bytes()[0]).toBe(99);
  });

  it("treats each snapshot as exact authority without inventing panes", () => {
    const { actions, pane, paneIds } = openStream();
    actions.addPane(image("keep"));
    actions.addPane(image("remove"));
    actions.setPaneSnapshot(MAIN, ["keep", "future"]);
    expect([pane("remove"), pane("future")]).toEqual([undefined, undefined]);
    expect(paneIds()).toEqual(["keep"]);
    actions.addPane(image("future"));
    expect(paneIds()).toEqual(["keep", "future"]);
  });

  it("holds a pane bound to an input until content answers the latest request", () => {
    const { actions, pane } = openPages();
    stream(actions, MAIN, 1, ["camera"]);
    const update = (data: number, revision: number, requests: string[]) =>
      actions.updatePane(MAIN, "camera", {
        _data: new Uint8Array([data]),
        _refresh_revision: revision,
        _refresh_requests: requests,
      });
    actions.updatePane(MAIN, "camera", {
      _refresh_controls: ["dataset", "timeline"],
    });
    update(1, 0, []);
    expect(actions.invalidateForInput("dataset", "first")).toBe(true);
    expect(actions.invalidateForInput("unbound", "none")).toBe(false);
    update(2, 0, []);
    expect(pane("camera")).toMatchObject({
      refreshPending: { requestId: "first" },
      props: { _data: new Uint8Array([1]) },
    });
    actions.invalidateForInput("timeline", "last");
    update(3, 1, ["first"]);
    expect(pane("camera").refreshPending?.requestId).toBe("last");
    update(4, 2, ["last"]);
    expect(pane("camera").refreshPending).toBeUndefined();
    // An older revision no longer applies.
    update(5, 1, ["first"]);
    expect(pane("camera").props).toMatchObject({ _data: new Uint8Array([4]) });
  });
});

it("names untitled panes by kind and number, and a blank title as none", () => {
  const pane = (kind: ViewportPane["kind"], title = "") =>
    ({ kind, paneId: "", props: { title } }) as unknown as ViewportPane;
  const page = {
    panes: {
      a: pane("image"),
      b: pane("plotly", "Loss"),
      c: pane("image", "  "),
      d: pane("empty"),
      e: pane("image", " Camera "),
    },
  } as unknown as ViewportPageState;
  expect({ ...paneNames(page) }).toEqual({
    a: "Image 1",
    b: "Loss",
    c: "Image 2",
    d: "Pane 1",
    e: "Camera",
  });
});

describe("persistence", () => {
  it("namespaces saved layouts by server and workspace", () => {
    const storage = memoryStorage();
    const first = openPages([MAIN], storage, "workspace-a");
    stream(first.actions, MAIN, 1, ["a", "b"]);
    const layout = first.state().pages[MAIN].layout;
    first.actions.commitUserLayout(dropPane(layout, "a", "b", "center"));
    expect(first.paneIds()).toEqual(["b", "a"]);
    expect([...storage.values.keys()]).toContain(
      viewportLayoutStorageKey("ws://server", "workspace-a", MAIN),
    );

    expect(openPages([MAIN], storage, "workspace-b").paneIds()).toEqual([]);
    const again = openPages([MAIN], storage, "workspace-a");
    expect(again.paneIds()).toEqual(["b", "a"]);
    stream(again.actions, MAIN, 1, ["a", "b"], false);
    again.actions.setPaneSnapshot(MAIN, ["a", "b"]);
    expect(again.paneIds()).toEqual(["b", "a"]);
  });

  it("falls back safely for malformed stored data", () => {
    const storage = memoryStorage();
    storage.values.set(LAYOUT_KEY, "not json");
    expect(openPages([MAIN], storage).paneIds()).toEqual([]);
  });

  it("keeps a page's saved arrangement through its empty first snapshot", () => {
    const storage = memoryStorage();
    const saved = { version: 1, root: { type: "pane", pane_id: "saved" } };
    storage.values.set(LAYOUT_KEY, JSON.stringify(saved));
    const { actions, paneIds } = openPages([MAIN, "analysis"], storage);
    expect([paneIds(), paneIds("analysis")]).toEqual([["saved"], []]);
    // A live client sees PageCreate and the page's empty baseline before the
    // caller can add panes.
    stream(actions, MAIN, 1, [], false);
    actions.setPaneSnapshot(MAIN, []);
    expect(paneIds()).toEqual([]);
    actions.addPane(image("saved"));
    expect(paneIds()).toEqual(["saved"]);
  });

  it.each([
    { stored: "analysis", pages: [MAIN, "analysis"], active: "analysis" },
    { stored: "removed", pages: ["first", MAIN], active: MAIN },
    { stored: null, pages: ["first", "second"], active: "first" },
  ])(
    "opens the stored page $stored if listed, else the default, else the first",
    ({ stored, pages, active }) => {
      const storage = memoryStorage();
      const key = activeViewportPageStorageKey("ws://server", "workspace");
      if (stored !== null) storage.values.set(key, stored);
      const { actions, store } = createViewportState(storage);
      actions.setPersistenceServer("ws://server");
      actions.setPersistenceWorkspace("workspace");
      for (const pageId of pages)
        actions.addPage(pageId, pageId, pageId === MAIN);
      expect(store.get()).toMatchObject({
        activePageId: null,
        catalogReady: false,
      });
      actions.finishPageCatalog(pages);
      expect(store.get()).toMatchObject({
        activePageId: active,
        catalogReady: true,
        stream: null,
      });
    },
  );

  it("remembers the selected page", () => {
    const storage = memoryStorage();
    openPages([MAIN, "analysis"], storage).actions.setActivePage("analysis");
    expect(openPages([MAIN, "analysis"], storage).state().activePageId).toBe(
      "analysis",
    );
  });
});

describe("page streams", () => {
  it("shows only a complete stream of the subscribed generation", () => {
    const { actions, state, view } = openPages();
    actions.beginPageSubscription(MAIN, 7);
    actions.beginPageStream(MAIN, 6);
    actions.beginPageStream("analysis", 7);
    actions.finishPageStream(MAIN, 7);
    expect(state().stream).toMatchObject({ phase: "subscribed" });

    actions.beginPageStream(MAIN, 7);
    actions.addPane(image("main"));
    actions.finishPageStream(MAIN, 6);
    actions.finishPageStream("analysis", 7);
    expect(view()).toBe("active default, showing nothing [], warm none, busy");
    actions.finishPageStream(MAIN, 7);
    expect(view()).toBe(
      "active default, showing default [main], warm none, ready",
    );
  });

  it("applies pane messages only to the accepting page stream", () => {
    const { actions, state, pane } = openPages([MAIN, "analysis"]);
    stream(actions, MAIN, 1, ["shared"], false);
    actions.addPane(image("shared", "analysis"));
    actions.updatePane("analysis", "shared", { title: "Result" });
    actions.setPaneSnapshot("analysis", []);
    actions.removePane("analysis", "shared");
    expect(state().pages.analysis.panes.shared).toBeUndefined();
    expect(pane("shared").props.title).toBe("shared");

    // A newer subscription closes the stream until its own begin arrives, so
    // frames still in flight from the old generation are ignored.
    actions.beginPageSubscription(MAIN, 2);
    actions.addPane(image("stale"));
    actions.beginPageStream(MAIN, 1);
    actions.addPane(image("stale"));
    expect(pane("stale")).toBeUndefined();
    actions.beginPageStream(MAIN, 2);
    actions.addPane(image("current"));
    expect(pane("current").kind).toBe("image");
  });

  it("retains one displayed snapshot and the catalog across reconnects until a fresh replay completes", () => {
    const { actions, state, view } = openPages();
    stream(actions, MAIN, 1, ["keep", "removed"]);
    const displayed = state().pages[MAIN];
    actions.reconnect();
    actions.reconnect();
    expect(state()).toMatchObject({ pageOrder: [MAIN], catalogReady: false });
    expect(state().pages[MAIN].panes).toEqual({});
    expect(state().transitionPage).toBe(displayed);
    expect(view()).toBe(
      "active default, showing default [keep removed], warm none, busy",
    );

    actions.addPage(MAIN, "Main", true);
    actions.finishPageCatalog([MAIN]);
    stream(actions, MAIN, 2, ["keep", "added"], false);
    expect(state().transitionPage).toBe(displayed);
    actions.finishPageStream(MAIN, 1);
    expect(isViewportPageReady(state())).toBe(false);
    actions.finishPageStream(MAIN, 2);
    expect(view()).toBe(
      "active default, showing default [keep added], warm none, ready",
    );
  });

  it("orders the catalog as the server lists it, dropping pages it no longer has", () => {
    const { actions, state } = openPages([MAIN, "gone", "kept"]);
    const pageOrder = state().pageOrder;
    actions.reconnect();
    for (const pageId of [MAIN, "kept"])
      actions.addPage(pageId, pageId, pageId === MAIN);
    expect(state().pageOrder).toBe(pageOrder);
    actions.addPage("added", "added", false);
    actions.finishPageCatalog([MAIN, "added", "kept"]);
    expect(state().pageOrder).toEqual([MAIN, "added", "kept"]);
    expect(Object.keys(state().pages)).toEqual([MAIN, "added", "kept"]);
  });

  it.each(["server", "workspace", "page"])(
    "discards reconnect content when its %s disappears",
    (owner) => {
      const { actions, state } = openPages();
      stream(actions, MAIN, 1, ["old"]);
      actions.reconnect();
      if (owner === "server") actions.setPersistenceServer("ws://different");
      else if (owner === "workspace") actions.setPersistenceWorkspace("other");
      else {
        actions.addPage("different", "Different", true);
        actions.finishPageCatalog(["different"]);
      }
      expect(displayedViewportPage(state())).toBeUndefined();
    },
  );

  it("keeps the outgoing page until an uncached target is ready, then keeps it warm", () => {
    const { actions, state, view } = openPages([MAIN, "analysis"]);
    stream(actions, MAIN, 1, ["main"]);
    const epoch = state().interactionEpoch;
    actions.setActivePage("analysis");
    expect(state().interactionEpoch).toBe(epoch + 1);
    stream(actions, "analysis", 2, ["chart"], false);
    expect(view()).toBe(
      "active analysis, showing default [main], warm none, busy",
    );
    expect(state().pages[MAIN].panes).toEqual({});
    actions.finishPageStream("analysis", 2);
    expect(view()).toBe(
      "active analysis, showing analysis [chart], warm default, ready",
    );
    // Each page keeps its own layout.
    expect(layoutPaneIds(state().pages[MAIN].layout)).toEqual(["main"]);

    // A cached target shows at once and keeps the cache through its refresh.
    actions.setActivePage(MAIN);
    stream(actions, MAIN, 3, [], false);
    expect(view()).toBe(
      "active default, showing default [main], warm analysis, busy",
    );
    expect(state().warmPage?.panes.chart?.kind).toBe("image");
    expect(state().pages.analysis.panes).toEqual({});
    actions.finishPageStream(MAIN, 3);
    expect(isViewportPageReady(state())).toBe(true);
  });

  it("evicts an older warm page for a cold third page", () => {
    const { actions, view } = openPages([MAIN, "analysis", "diagnostics"]);
    stream(actions, MAIN, 1, ["main"]);
    actions.setActivePage("analysis");
    stream(actions, "analysis", 2, ["chart"]);
    actions.setActivePage(MAIN);
    stream(actions, MAIN, 3, ["main"]);
    actions.setActivePage("diagnostics");
    stream(actions, "diagnostics", 4, ["diagnostic"], false);
    expect(view()).toBe(
      "active diagnostics, showing default [main], warm none, busy",
    );
    actions.finishPageStream("diagnostics", 4);
    expect(view()).toBe(
      "active diagnostics, showing diagnostics [diagnostic], warm default, ready",
    );
  });

  it("never promotes an abandoned partial refresh into the warm cache", () => {
    const { actions, state, view } = openPages([MAIN, "analysis"]);
    stream(actions, MAIN, 1, ["main"]);
    actions.setActivePage("analysis");
    stream(actions, "analysis", 2, ["partial"], false);
    actions.setActivePage(MAIN);
    actions.finishPageStream("analysis", 2);
    actions.setActivePage("analysis");
    actions.beginPageSubscription("analysis", 3);
    expect(view()).toBe(
      "active analysis, showing default [main], warm none, busy",
    );
    expect(state().pages.analysis.panes).toEqual({});
  });

  it("gives a host of the previous page nothing of the new page", () => {
    const { actions, state } = openPages([MAIN, "analysis"]);
    stream(actions, MAIN, 1, ["shared"]);
    actions.setActivePage("analysis");
    stream(actions, "analysis", 2, ["shared"]);
    expect(displayedViewportPane(state(), MAIN, "shared")).toBeUndefined();
    expect(displayedViewportPane(state(), "analysis", "shared")).toBe(
      state().pages.analysis.panes.shared,
    );
  });

  it("ignores layout commits while a transition page is displayed", () => {
    const { actions, state } = openPages([MAIN, "analysis"]);
    stream(actions, MAIN, 1, ["a", "b"]);
    actions.setActivePage("analysis");
    const before = state();
    const shown = before.transitionPage!.layout;
    actions.commitUserLayout(dropPane(shown, "a", "b", "center"));
    expect(state()).toBe(before);
  });
});

describe("pane zoom", () => {
  function zoomable(storage: ReturnType<typeof memoryStorage> | null = null) {
    const workspace = openPages([MAIN, "analysis"], storage);
    stream(workspace.actions, MAIN, 1, ["left", "right"]);
    return {
      ...workspace,
      zoomed: () => zoomedViewportPaneId(workspace.state()),
    };
  }

  it("zooms one pane of the displayed page and restores it", () => {
    const { actions, state, paneIds, zoomed } = zoomable();
    expect(zoomed()).toBeNull();
    const epoch = state().interactionEpoch;
    actions.setZoomedPane("right");
    expect(zoomed()).toBe("right");
    // Gestures that started from the tiled geometry are cancelled.
    expect(state().interactionEpoch).toBe(epoch + 1);
    actions.setZoomedPane("left");
    actions.setZoomedPane("absent");
    expect(zoomed()).toBe("left");
    actions.setZoomedPane(null);
    expect(zoomed()).toBeNull();
    expect(paneIds()).toEqual(["left", "right"]);
  });

  it("ignores zoom until the page is interactive", () => {
    const { actions, state } = openStream();
    actions.addPane(image("only"));
    actions.setZoomedPane("only");
    expect(state().zoomedPanes).toEqual({});
  });

  it("keeps each page's zoom across switches and reconnects without persisting it", () => {
    const storage = memoryStorage();
    const { actions, state, zoomed } = zoomable(storage);
    const stored = new Map(storage.values);
    actions.setZoomedPane("right");
    expect(storage.values).toEqual(stored);

    actions.setActivePage("analysis");
    stream(actions, "analysis", 2, ["chart"]);
    expect(zoomed()).toBeNull();
    // The retained snapshot shows its zoom while the page replays.
    actions.setActivePage(MAIN);
    expect(zoomed()).toBe("right");
    stream(actions, MAIN, 3, ["left", "right"]);
    expect(zoomed()).toBe("right");
    actions.reconnect();
    expect(zoomed()).toBe("right");
    actions.setPersistenceWorkspace("different");
    expect(state().zoomedPanes).toEqual({});
  });

  it.each(["removed", "hidden", "pruned"])(
    "drops the zoom when the zoomed pane is %s",
    (change) => {
      const { actions, state, zoomed } = zoomable();
      actions.setZoomedPane("right");
      if (change === "removed") actions.removePane(MAIN, "right");
      else if (change === "hidden")
        actions.updatePane(MAIN, "right", { visible: false });
      else actions.setPaneSnapshot(MAIN, ["left"]);
      expect(state().zoomedPanes).toEqual({});
      if (change === "hidden") {
        actions.updatePane(MAIN, "right", { visible: true });
        expect(zoomed()).toBeNull();
      }
    },
  );
});

describe("layout reset", () => {
  const layout = (state: () => ViewportState, pageId = MAIN) =>
    state().pages[pageId].layout;

  it("returns the panes to where a browser without a saved arrangement puts them", () => {
    const storage = memoryStorage();
    const { actions, state } = openPages([MAIN], storage);
    const declared = [
      declare("a"),
      declare("b", "bottom", "a"),
      declare("c", "right", "b", ["b"]),
    ];
    stream(actions, MAIN, 1, [], false);
    for (const message of declared) actions.addPane(message);
    actions.finishPageStream(MAIN, 1);
    actions.commitUserLayout(dropPane(layout(state), "a", "c", "center"));
    actions.setZoomedPane("b");
    // Added after the viewer's rearrangement: one beside its anchor there,
    // and one created hidden, then shown.
    const added = [
      declare("d", "left", "c"),
      declare("e", "right", "d", [], false),
    ];
    for (const message of added) actions.addPane(message);
    actions.updatePane(MAIN, "e", { visible: true });

    // What the server replays to a browser that never saw the page: the
    // declarations in creation order, then the later update.
    const fresh = openPages();
    stream(fresh.actions, MAIN, 1, [], false);
    for (const message of [...declared, ...added])
      fresh.actions.addPane(message);
    fresh.actions.updatePane(MAIN, "e", { visible: true });
    fresh.actions.finishPageStream(MAIN, 1);
    expect(layout(state)).not.toEqual(layout(fresh.state));

    const epoch = state().interactionEpoch;
    actions.resetLayout();
    expect(layout(state)).toEqual(layout(fresh.state));
    expect(state().zoomedPanes).toEqual({});
    expect(state().interactionEpoch).toBe(epoch + 1);
    // It is the arrangement saved, so a reload keeps it.
    expect(layout(openPages([MAIN], storage).state)).toEqual(layout(state));
  });

  it("is offered while the page on screen shows a pane", () => {
    const { actions, state } = openPages([MAIN, "empty"]);
    expect(showsViewportPanes(state())).toBe(false);
    stream(actions, MAIN, 1, ["a"]);
    expect(showsViewportPanes(state())).toBe(true);
    // The page switched from stays on screen until the next one is ready.
    actions.setActivePage("empty");
    stream(actions, "empty", 2, [], false);
    expect(showsViewportPanes(state())).toBe(true);
    actions.finishPageStream("empty", 2);
    expect(showsViewportPanes(state())).toBe(false);
  });

  it("resets only the shown page's visible panes, once it is ready", () => {
    const { actions, state, paneIds } = openPages([MAIN, "analysis"]);
    stream(actions, MAIN, 1, ["a", "b", "hidden"]);
    actions.updatePane(MAIN, "hidden", { visible: false });
    actions.commitUserLayout(dropPane(layout(state), "a", "b", "center"));
    expect(paneIds()).toEqual(["b", "a"]);
    actions.resetLayout();
    expect(paneIds()).toEqual(["a", "b"]);

    actions.setActivePage("analysis");
    stream(actions, "analysis", 2, ["x", "y"], false);
    const before = state();
    actions.resetLayout();
    expect(state()).toBe(before);
    actions.finishPageStream("analysis", 2);
    actions.commitUserLayout(
      dropPane(layout(state, "analysis"), "x", "y", "center"),
    );
    actions.resetLayout();
    expect(paneIds("analysis")).toEqual(["x", "y"]);
  });
});
