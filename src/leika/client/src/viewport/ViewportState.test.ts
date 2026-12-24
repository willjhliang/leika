import { describe, expect, it } from "vitest";

import { dropPane, layoutPaneIds } from "./layout";
import {
  activeViewportPageStorageKey,
  createViewportState,
  paneNames,
  showsViewportPanes,
  type ViewportPageState,
  type ViewportPane,
  type ViewportPaneCreateMessage,
  type ViewportState,
  viewportLayoutStorageKey,
  zoomedViewportPaneId,
} from "./ViewportState";

const MAIN = "default";
const LAYOUT_KEY = viewportLayoutStorageKey("ws://server", "workspace", MAIN);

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

/** A workspace whose replay listed `pageIds` and, unless `replayed` is
 * false, is complete. */
function openPages(
  pageIds: readonly string[] = [MAIN],
  storage: ReturnType<typeof memoryStorage> | null = null,
  workspace = "workspace",
  replayed = true,
  tab: ReturnType<typeof memoryStorage> | null = null,
) {
  const { actions, store } = createViewportState(storage, tab);
  actions.setPersistenceServer("ws://server");
  actions.setPersistenceWorkspace(workspace);
  for (const pageId of pageIds)
    actions.addPage(pageId, pageId, pageId === MAIN);
  actions.finishPageCatalog(pageIds);
  if (replayed) actions.completeReplay();
  const state = store.get;
  return {
    actions,
    state,
    paneIds: (pageId = MAIN) => layoutPaneIds(state().pages[pageId].layout),
    pane: (paneId: string, pageId = MAIN) =>
      state().pages[pageId].panes[paneId],
    /** Add an image pane for each of `paneIds` to `pageId`. */
    add: (pageId: string, ...paneIds: string[]) => {
      for (const paneId of paneIds) actions.addPane(image(paneId, pageId));
    },
  };
}

describe("panes", () => {
  it("lays out exactly the visible panes", () => {
    const { actions, paneIds } = openPages();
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
    const { actions, state, pane } = openPages();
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
    const { actions, state, pane } = openPages();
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
    const { actions, state, pane } = openPages();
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
    const { actions, pane, paneIds } = openPages();
    actions.addPane(image("keep"));
    actions.addPane(image("remove"));
    actions.setPaneSnapshot(MAIN, ["keep", "future"]);
    expect([pane("remove"), pane("future")]).toEqual([undefined, undefined]);
    expect(paneIds()).toEqual(["keep"]);
    actions.addPane(image("future"));
    expect(paneIds()).toEqual(["keep", "future"]);
  });

  it("holds a pane bound to an input until an update answers the latest request", () => {
    const { actions, pane, add } = openPages();
    add(MAIN, "camera");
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
    // A receipt without content settles the refresh on the content shown.
    actions.invalidateForInput("dataset", "unchanged");
    actions.updatePane(MAIN, "camera", {
      _refresh_revision: 3,
      _refresh_requests: ["unchanged"],
    });
    expect(pane("camera")).toMatchObject({
      refreshPending: undefined,
      props: { _data: new Uint8Array([4]), _refresh_revision: 3 },
    });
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
    first.add(MAIN, "a", "b");
    const layout = first.state().pages[MAIN].layout;
    first.actions.commitUserLayout(dropPane(layout, "a", "b", "center"));
    expect(first.paneIds()).toEqual(["b", "a"]);
    expect([...storage.values.keys()]).toContain(
      viewportLayoutStorageKey("ws://server", "workspace-a", MAIN),
    );

    expect(openPages([MAIN], storage, "workspace-b").paneIds()).toEqual([]);
    const again = openPages([MAIN], storage, "workspace-a");
    expect(again.paneIds()).toEqual(["b", "a"]);
    again.add(MAIN, "a", "b");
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
        replay: "loading",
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

describe("pages and replay", () => {
  it("marks the replay loading, then complete, then refreshing on a reconnect", () => {
    const { actions, state } = openPages([MAIN], null, "workspace", false);
    expect(state().replay).toBe("loading");
    // A reconnect before the first replay completes is still a first load.
    actions.reconnect();
    expect(state().replay).toBe("loading");
    actions.completeReplay();
    expect(state().replay).toBe("complete");
    actions.reconnect();
    expect(state()).toMatchObject({
      replay: "refreshing",
      catalogReady: false,
    });
    actions.completeReplay();
    actions.clearPages();
    expect(state().replay).toBe("loading");
  });

  it("applies pane messages to every page, active or not", () => {
    const { actions, state, pane, paneIds, add } = openPages([
      MAIN,
      "analysis",
    ]);
    add(MAIN, "shared");
    add("analysis", "shared", "chart");
    actions.updatePane("analysis", "shared", { title: "Result" });
    expect(pane("shared", "analysis").props.title).toBe("Result");
    expect(pane("shared").props.title).toBe("shared");
    actions.removePane("analysis", "chart");
    expect(paneIds("analysis")).toEqual(["shared"]);
    actions.setPaneSnapshot("analysis", []);
    expect(state().pages.analysis.panes).toEqual({});
    expect(paneIds()).toEqual(["shared"]);
    // Messages for a page the catalog does not list are ignored.
    add("unknown", "pane");
    expect(state().pages.unknown).toBeUndefined();
  });

  it("switches pages at once, keeping each page's panes", () => {
    const { actions, state, add } = openPages([MAIN, "analysis"]);
    add(MAIN, "main");
    add("analysis", "chart");
    const pages = state().pages;
    actions.setActivePage("analysis");
    expect(state().activePageId).toBe("analysis");
    expect(state().pages).toBe(pages);
    actions.setActivePage("absent");
    expect(state().activePageId).toBe("analysis");
  });

  it("keeps every page and pane through a reconnect, pruning what the replay drops", () => {
    const { actions, state, pane, paneIds, add } = openPages([
      MAIN,
      "analysis",
    ]);
    add(MAIN, "keep", "removed");
    add("analysis", "chart", "gone");
    const before = state().pages;
    actions.reconnect();
    expect(state().pages).toBe(before);

    // The replay: each page, its panes and its snapshot.
    actions.addPage(MAIN, MAIN, true);
    actions.addPage("analysis", "analysis", false);
    expect(state().pages).toEqual(before);
    actions.setPaneSnapshot(MAIN, ["keep", "added"]);
    add(MAIN, "keep", "added");
    actions.setPaneSnapshot("analysis", ["chart"]);
    add("analysis", "chart");
    actions.finishPageCatalog([MAIN, "analysis"]);
    actions.completeReplay();

    expect(paneIds()).toEqual(["keep", "added"]);
    expect(paneIds("analysis")).toEqual(["chart"]);
    // An equal pane keeps its identity, so nothing re-renders it.
    expect(pane("keep")).toBe(before[MAIN].panes.keep);
    expect(pane("chart", "analysis")).toBe(before.analysis.panes.chart);
  });

  it("keeps a pane's identity when the replay ends where it began", () => {
    const { actions, pane, add } = openPages();
    add(MAIN, "image");
    const before = pane("image");
    actions.reconnect();
    // A creation with older props, then the update that brings them back.
    actions.addPane(image("image", MAIN, { title: "older" }));
    expect(pane("image").props.title).toBe("older");
    actions.updatePane(MAIN, "image", { title: "image" });
    expect(pane("image")).toBe(before);
    actions.completeReplay();
    // Live content is new content.
    actions.addPane(image("image", MAIN, { title: "image" }));
    expect(pane("image")).not.toBe(before);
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
      const { actions, state, add } = openPages();
      add(MAIN, "old");
      actions.reconnect();
      if (owner === "server") actions.setPersistenceServer("ws://different");
      else if (owner === "workspace") actions.setPersistenceWorkspace("other");
      else {
        actions.addPage("different", "Different", true);
        actions.finishPageCatalog(["different"]);
      }
      expect(state().pages[MAIN]).toBeUndefined();
    },
  );

  it("ignores layout commits until the replay is complete", () => {
    const { actions, state, add } = openPages();
    add(MAIN, "a", "b");
    actions.reconnect();
    const before = state();
    actions.commitUserLayout(
      dropPane(before.pages[MAIN].layout, "a", "b", "center"),
    );
    expect(state()).toBe(before);
  });
});

describe("pane zoom", () => {
  function zoomable(
    storage: ReturnType<typeof memoryStorage> | null = null,
    tab: ReturnType<typeof memoryStorage> | null = null,
  ) {
    const workspace = openPages(
      [MAIN, "analysis"],
      storage,
      "workspace",
      true,
      tab,
    );
    workspace.add(MAIN, "left", "right");
    return {
      ...workspace,
      zoomed: (pageId?: string) =>
        zoomedViewportPaneId(workspace.state(), pageId),
    };
  }

  it("zooms one pane of the active page and restores it", () => {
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

  it("ignores zoom until the replay is complete", () => {
    const { actions, state, add } = openPages([MAIN], null, "workspace", false);
    add(MAIN, "only");
    actions.setZoomedPane("only");
    expect(state().zoomedPanes).toEqual({});
  });

  it("keeps each page's zoom across switches, reconnects and the tab's reloads", () => {
    const storage = memoryStorage();
    const tab = memoryStorage();
    const { actions, state, zoomed, add } = zoomable(storage, tab);
    const stored = new Map(storage.values);
    actions.setZoomedPane("right");
    // Kept for this tab, not for every visit.
    expect(storage.values).toEqual(stored);

    // A reload zooms the pane again once the replay has laid it out.
    const reloaded = (...paneIds: string[]) => {
      const again = openPages([MAIN], storage, "workspace", false, tab);
      again.add(MAIN, ...paneIds);
      expect(zoomedViewportPaneId(again.state())).toBeNull();
      again.actions.completeReplay();
      return zoomedViewportPaneId(again.state());
    };
    expect(reloaded("left", "right")).toBe("right");
    expect(zoomable(storage, memoryStorage()).zoomed()).toBeNull();

    actions.setActivePage("analysis");
    add("analysis", "chart");
    expect(zoomed()).toBeNull();
    expect(zoomed(MAIN)).toBe("right");
    actions.setActivePage(MAIN);
    expect(zoomed()).toBe("right");
    actions.reconnect();
    expect(zoomed()).toBe("right");
    actions.setPersistenceWorkspace("different");
    expect(state().zoomedPanes).toEqual({});
    // A zoomed pane gone by the reload ends the zoom.
    expect(reloaded("left")).toBeNull();
    expect(reloaded("left", "right")).toBeNull();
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
    for (const message of declared) actions.addPane(message);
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
    for (const message of [...declared, ...added])
      fresh.actions.addPane(message);
    fresh.actions.updatePane(MAIN, "e", { visible: true });
    expect(layout(state)).not.toEqual(layout(fresh.state));

    const epoch = state().interactionEpoch;
    actions.resetLayout();
    expect(layout(state)).toEqual(layout(fresh.state));
    expect(state().zoomedPanes).toEqual({});
    expect(state().interactionEpoch).toBe(epoch + 1);
    // It is the arrangement saved, so a reload keeps it.
    expect(layout(openPages([MAIN], storage).state)).toEqual(layout(state));
  });

  it("is offered while the active page shows a pane, once it can show", () => {
    const { actions, state, add } = openPages(
      [MAIN, "empty"],
      null,
      "workspace",
      false,
    );
    add(MAIN, "a");
    expect(showsViewportPanes(state())).toBe(false);
    actions.completeReplay();
    expect(showsViewportPanes(state())).toBe(true);
    actions.setActivePage("empty");
    expect(showsViewportPanes(state())).toBe(false);
  });

  it("resets only the active page's visible panes, once replayed", () => {
    const { actions, state, paneIds, add } = openPages([MAIN, "analysis"]);
    add(MAIN, "a", "b", "hidden");
    actions.updatePane(MAIN, "hidden", { visible: false });
    actions.commitUserLayout(dropPane(layout(state), "a", "b", "center"));
    expect(paneIds()).toEqual(["b", "a"]);
    actions.resetLayout();
    expect(paneIds()).toEqual(["a", "b"]);

    actions.setActivePage("analysis");
    add("analysis", "x", "y");
    actions.commitUserLayout(
      dropPane(layout(state, "analysis"), "x", "y", "center"),
    );
    actions.reconnect();
    const before = state();
    actions.resetLayout();
    expect(state()).toBe(before);
    actions.completeReplay();
    actions.resetLayout();
    expect(paneIds("analysis")).toEqual(["x", "y"]);
    expect(paneIds()).toEqual(["a", "b"]);
  });
});
