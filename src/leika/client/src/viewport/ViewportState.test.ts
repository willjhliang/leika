import { describe, expect, it } from "vitest";

import { collectViewportPaneIds, dropViewportPane } from "./layoutModel";
import {
  activeViewportPageStorageKey,
  createViewportState,
  displayedViewportPage,
  displayedViewportPane,
  isViewportPageReady,
  type ViewportPaneCreateMessage,
  type ViewportSession,
  viewportLayoutStorageKey,
  zoomedViewportPaneId,
} from "./ViewportState";
import type { PersistedStorage } from "../utils/persisted";

const MAIN = "default";

type Actions = ViewportSession["actions"];
type ImageMessage = Extract<
  ViewportPaneCreateMessage,
  { type: "ViewportImageMessage" }
>;

class MemoryStorage implements PersistedStorage {
  readonly values = new Map<string, string>();
  getItem(key: string): string | null {
    return this.values.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.values.set(key, value);
  }
}

function image(
  paneId: string,
  overrides: Partial<ImageMessage> = {},
): ImageMessage {
  return {
    type: "ViewportImageMessage",
    page_id: MAIN,
    pane_id: paneId,
    props: {
      _data: new Uint8Array(0),
      _format: "png",
      title: paneId,
      visible: true,
      loading: false,
      fit: "fit",
    },
    ...overrides,
  };
}

/** A workspace whose finished catalog lists `pageIds`. */
function openPages(
  pageIds: readonly string[] = [MAIN],
  storage: PersistedStorage | null = null,
  workspace = "workspace",
) {
  const { actions, store } = createViewportState(storage);
  actions.setPersistenceServer("ws://server");
  actions.setPersistenceWorkspace(workspace);
  for (const pageId of pageIds)
    actions.addPage(pageId, pageId, pageId === MAIN);
  actions.finishPageCatalog(pageIds);
  return {
    actions,
    state: store.get,
    paneIds: (pageId = MAIN) =>
      collectViewportPaneIds(store.get().pages[pageId].layout),
    pane: (paneId: string) => store.get().pages[MAIN].panes[paneId],
    /** What is on screen, and what is cached. */
    view: () => {
      const state = store.get();
      const shown = displayedViewportPage(state);
      return {
        active: state.activePageId,
        shown: shown?.pageId ?? null,
        shownPanes: Object.keys(shown?.panes ?? {}),
        warm: state.warmPage?.pageId ?? null,
        ready: isViewportPageReady(state),
      };
    },
  };
}

/** Open `generation` of `pageId`, stream image panes into it and, unless
 * `finish` is false, complete it. */
function streamPage(
  actions: Actions,
  pageId: string,
  generation: number,
  paneIds: readonly string[] = [],
  finish = true,
): void {
  actions.beginPageSubscription(pageId, generation);
  actions.beginPageStream(pageId, generation);
  for (const paneId of paneIds)
    actions.addPane(image(paneId, { page_id: pageId }));
  if (finish) actions.finishPageStream(pageId, generation);
}

/** A workspace streaming its one page, not yet complete. */
function openStream() {
  const workspace = openPages();
  streamPage(workspace.actions, MAIN, 1, [], false);
  return workspace;
}

describe("panes", () => {
  it("lays out exactly the visible panes", () => {
    const { actions, paneIds } = openStream();
    expect(paneIds()).toEqual([]);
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

  it("updates content in place without touching the layout", () => {
    const { actions, state, pane } = openStream();
    actions.addPane(image("image"));
    actions.addPane({
      ...image("viser"),
      type: "ViewportViserMessage",
      props: { _url: "/viser/1/", title: "", visible: true, loading: false },
    });
    actions.addPane({
      ...image("video"),
      type: "ViewportVideoMessage",
      props: {
        _url: "/task.mp4",
        autoplay: true,
        loop: true,
        muted: true,
        controls: true,
        sync_group: null,
        fps: null,
        title: "Videos",
        visible: true,
        loading: false,
      },
    });
    const layout = state().pages[MAIN].layout;
    actions.updatePane(MAIN, "image", {
      title: "updated",
      fit: "fill",
      loading: "Indexing · 2,048 frames",
    });
    actions.updatePane(MAIN, "viser", { _url: "http://viser.example:9000" });
    actions.updatePane(MAIN, "video", { _url: "/other.mp4" });
    expect(pane("image").props).toMatchObject({
      title: "updated",
      fit: "fill",
      loading: "Indexing · 2,048 frames",
    });
    expect(pane("viser").props).toMatchObject({
      _url: "http://viser.example:9000",
    });
    expect(pane("video").props).toMatchObject({ _url: "/other.mp4" });
    expect(state().pages[MAIN].layout).toBe(layout);
  });

  it("replaces a pane's content kind in place", () => {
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
    const empty = {
      ...image("a"),
      type: "ViewportEmptyMessage" as const,
      props: { title: "Preview", visible: true, loading: false },
    };
    actions.addPane(empty);
    expect(pane("a")).toEqual({
      kind: "empty",
      paneId: "a",
      props: empty.props,
    });
    actions.addPane({
      ...image("a"),
      type: "ViewportViserMessage",
      props: { _url: "/viser/1/", title: "a", visible: true, loading: false },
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
    actions.addPane(
      image("image", { props: { ...image("image").props, _data: oneByte } }),
    );
    const bytes = () => {
      const current = pane("image");
      if (current.kind !== "image") throw new Error("Expected image");
      return current.props._data;
    };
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
    expect(pane("remove")).toBeUndefined();
    expect(pane("future")).toBeUndefined();
    expect(paneIds()).toEqual(["keep"]);
    actions.addPane(image("future"));
    expect(paneIds()).toEqual(["keep", "future"]);
  });
});

describe("persistence", () => {
  it("namespaces saved layouts by server and workspace", () => {
    const storage = new MemoryStorage();
    const first = openPages([MAIN], storage, "workspace-a");
    streamPage(first.actions, MAIN, 1, ["a", "b"]);
    first.actions.commitUserLayout(
      dropViewportPane(first.state().pages[MAIN].layout, "a", "b", "center"),
    );
    expect(first.paneIds()).toEqual(["b", "a"]);
    expect([...storage.values.keys()]).toContain(
      viewportLayoutStorageKey("ws://server", "workspace-a", MAIN),
    );

    expect(openPages([MAIN], storage, "workspace-b").paneIds()).toEqual([]);
    const again = openPages([MAIN], storage, "workspace-a");
    expect(again.paneIds()).toEqual(["b", "a"]);
    streamPage(again.actions, MAIN, 1, ["a", "b"], false);
    again.actions.setPaneSnapshot(MAIN, ["a", "b"]);
    expect(again.paneIds()).toEqual(["b", "a"]);
  });

  it("falls back safely for malformed stored data", () => {
    const storage = new MemoryStorage();
    storage.values.set(
      viewportLayoutStorageKey("ws://server", "workspace", MAIN),
      "not json",
    );
    expect(openPages([MAIN], storage).paneIds()).toEqual([]);
  });

  it("keeps a page's saved arrangement through its empty first snapshot", () => {
    const storage = new MemoryStorage();
    storage.values.set(
      viewportLayoutStorageKey("ws://server", "workspace", MAIN),
      JSON.stringify({ version: 1, root: { type: "pane", pane_id: "saved" } }),
    );
    const { actions, paneIds } = openPages([MAIN, "analysis"], storage);
    expect(paneIds()).toEqual(["saved"]);
    expect(paneIds("analysis")).toEqual([]);
    // A live client sees PageCreate and the page's empty baseline before the
    // caller can add panes.
    streamPage(actions, MAIN, 1, [], false);
    actions.setPaneSnapshot(MAIN, []);
    expect(paneIds()).toEqual([]);
    actions.addPane(image("saved"));
    expect(paneIds()).toEqual(["saved"]);
  });
});

describe("pages", () => {
  it("waits for the catalog, then restores the preferred page", () => {
    const storage = new MemoryStorage();
    storage.values.set(
      activeViewportPageStorageKey("ws://server", "workspace"),
      "analysis",
    );
    const { actions, store } = createViewportState(storage);
    actions.setPersistenceServer("ws://server");
    actions.setPersistenceWorkspace("workspace");
    actions.addPage(MAIN, "Main", true);
    actions.addPage("analysis", "Analysis", false);
    expect(store.get()).toMatchObject({
      activePageId: null,
      catalogReady: false,
    });
    actions.finishPageCatalog([MAIN, "analysis"]);
    expect(store.get()).toMatchObject({
      activePageId: "analysis",
      catalogReady: true,
      pageStream: null,
    });
  });

  it("falls back from an absent preference to the default, then to the first page", () => {
    const storage = new MemoryStorage();
    storage.values.set(
      activeViewportPageStorageKey("ws://server", "workspace"),
      "removed",
    );
    expect(openPages(["first", MAIN], storage).view().active).toBe(MAIN);
    expect(openPages(["first", "second"]).view().active).toBe("first");
  });

  it("remembers the selected page", () => {
    const storage = new MemoryStorage();
    openPages([MAIN, "analysis"], storage).actions.setActivePage("analysis");
    expect(openPages([MAIN, "analysis"], storage).view().active).toBe(
      "analysis",
    );
  });

  it("shows only a complete stream of the subscribed generation", () => {
    const { actions, state, view } = openPages();
    actions.beginPageSubscription(MAIN, 7);
    actions.beginPageStream(MAIN, 6);
    actions.beginPageStream("analysis", 7);
    actions.finishPageStream(MAIN, 7);
    expect(state().pageStream).toMatchObject({ accepting: false });

    actions.beginPageStream(MAIN, 7);
    actions.addPane(image("main"));
    actions.finishPageStream(MAIN, 6);
    actions.finishPageStream("analysis", 7);
    expect(view()).toMatchObject({ shown: null, ready: false });

    actions.finishPageStream(MAIN, 7);
    expect(view()).toEqual({
      active: MAIN,
      shown: MAIN,
      shownPanes: ["main"],
      warm: null,
      ready: true,
    });
  });

  it("applies pane messages only to the accepting page stream", () => {
    const { actions, state, pane } = openPages([MAIN, "analysis"]);
    streamPage(actions, MAIN, 1, ["shared"], false);
    actions.addPane(image("shared", { page_id: "analysis" }));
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

  it("retains one displayed snapshot across reconnects until a fresh replay completes", () => {
    const { actions, state, view } = openPages();
    streamPage(actions, MAIN, 1, ["keep", "removed"]);
    const displayed = state().pages[MAIN];

    actions.reconnect();
    actions.reconnect();
    expect(state()).toMatchObject({ pages: {}, catalogReady: false });
    expect(state().transitionPage).toBe(displayed);
    expect(view()).toMatchObject({ active: MAIN, shown: MAIN, ready: false });

    actions.addPage(MAIN, "Main", true);
    actions.finishPageCatalog([MAIN]);
    streamPage(actions, MAIN, 2, ["keep", "added"], false);
    expect(state().transitionPage).toBe(displayed);
    actions.finishPageStream(MAIN, 1);
    expect(view().ready).toBe(false);

    actions.finishPageStream(MAIN, 2);
    expect(view()).toMatchObject({
      shownPanes: ["keep", "added"],
      ready: true,
    });
  });

  it.each(["server", "workspace", "page"])(
    "discards reconnect content when its %s disappears",
    (owner) => {
      const { actions, view } = openPages();
      streamPage(actions, MAIN, 1, ["old"]);
      actions.reconnect();
      if (owner === "server") actions.setPersistenceServer("ws://different");
      else if (owner === "workspace")
        actions.setPersistenceWorkspace("different");
      else {
        actions.addPage("different", "Different", true);
        actions.finishPageCatalog(["different"]);
      }
      expect(view().shown).toBeNull();
    },
  );

  it("keeps the outgoing page on screen until an uncached target is ready", () => {
    const { actions, state, view } = openPages([MAIN, "analysis"]);
    streamPage(actions, MAIN, 1, ["main"]);
    const before = state().interactionEpoch;

    actions.setActivePage("analysis");
    expect(state().interactionEpoch).toBe(before + 1);
    streamPage(actions, "analysis", 2, ["chart"], false);
    expect(view()).toEqual({
      active: "analysis",
      shown: MAIN,
      shownPanes: ["main"],
      warm: null,
      ready: false,
    });
    expect(state().pages[MAIN].panes).toEqual({});

    actions.finishPageStream("analysis", 2);
    expect(view()).toEqual({
      active: "analysis",
      shown: "analysis",
      shownPanes: ["chart"],
      warm: MAIN,
      ready: true,
    });
    expect(state().warmPage?.panes.main?.kind).toBe("image");
    // Each page keeps its own layout.
    expect(collectViewportPaneIds(state().pages[MAIN].layout)).toEqual([
      "main",
    ]);
  });

  it("shows a cached target at once and keeps the cache through its refresh", () => {
    const { actions, state, view } = openPages([MAIN, "analysis"]);
    streamPage(actions, MAIN, 1, ["main"]);
    actions.setActivePage("analysis");
    streamPage(actions, "analysis", 2, ["chart"]);

    actions.setActivePage(MAIN);
    streamPage(actions, MAIN, 3, [], false);
    expect(view()).toEqual({
      active: MAIN,
      shown: MAIN,
      shownPanes: ["main"],
      warm: "analysis",
      ready: false,
    });
    expect(state().warmPage?.panes.chart?.kind).toBe("image");
    expect(state().pages.analysis.panes).toEqual({});
    actions.finishPageStream(MAIN, 3);
    expect(view().ready).toBe(true);
  });

  it("evicts an older warm page for a cold third page", () => {
    const { actions, view } = openPages([MAIN, "analysis", "diagnostics"]);
    streamPage(actions, MAIN, 1, ["main"]);
    actions.setActivePage("analysis");
    streamPage(actions, "analysis", 2, ["chart"]);
    actions.setActivePage(MAIN);
    streamPage(actions, MAIN, 3, ["main"]);
    expect(view().warm).toBe("analysis");

    actions.setActivePage("diagnostics");
    streamPage(actions, "diagnostics", 4, ["diagnostic"], false);
    expect(view()).toMatchObject({ shown: MAIN, shownPanes: ["main"] });
    expect(view().warm).toBeNull();
    actions.finishPageStream("diagnostics", 4);
    expect(view()).toMatchObject({ shown: "diagnostics", warm: MAIN });
  });

  it("never promotes an abandoned partial refresh into the warm cache", () => {
    const { actions, state, view } = openPages([MAIN, "analysis"]);
    streamPage(actions, MAIN, 1, ["main"]);
    actions.setActivePage("analysis");
    streamPage(actions, "analysis", 2, ["partial"], false);
    actions.setActivePage(MAIN);
    actions.finishPageStream("analysis", 2);
    actions.setActivePage("analysis");
    actions.beginPageSubscription("analysis", 3);
    expect(view()).toMatchObject({
      active: "analysis",
      shown: MAIN,
      shownPanes: ["main"],
      warm: null,
    });
    expect(state().pages.analysis.panes).toEqual({});
  });

  it("gives a host of the previous page nothing of the new page", () => {
    const { actions, state } = openPages([MAIN, "analysis"]);
    streamPage(actions, MAIN, 1, ["shared"]);
    actions.setActivePage("analysis");
    streamPage(actions, "analysis", 2, ["shared"]);
    expect(displayedViewportPane(state(), MAIN, "shared")).toBeUndefined();
    expect(displayedViewportPane(state(), "analysis", "shared")).toBe(
      state().pages.analysis.panes.shared,
    );
  });

  it("ignores layout commits while a transition page is displayed", () => {
    const { actions, state } = openPages([MAIN, "analysis"]);
    streamPage(actions, MAIN, 1, ["a", "b"]);
    actions.setActivePage("analysis");
    const before = state();
    actions.commitUserLayout(
      dropViewportPane(before.transitionPage!.layout, "a", "b", "center"),
    );
    expect(state()).toBe(before);
  });
});

it("holds a pane bound to an input until content answers the latest request", () => {
  const { actions, pane } = openPages();
  streamPage(actions, MAIN, 1, ["camera"]);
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
  expect(pane("camera")).toMatchObject({
    refreshPending: { requestId: "last" },
  });
  update(4, 2, ["last"]);
  expect(pane("camera").refreshPending).toBeUndefined();
  // An older revision no longer applies.
  update(5, 1, ["first"]);
  expect(pane("camera").props).toMatchObject({ _data: new Uint8Array([4]) });
});

describe("pane zoom", () => {
  function zoomable(storage: PersistedStorage | null = null) {
    const workspace = openPages([MAIN, "analysis"], storage);
    streamPage(workspace.actions, MAIN, 1, ["left", "right"]);
    const zoomed = () => zoomedViewportPaneId(workspace.state());
    return { ...workspace, zoomed };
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
    const storage = new MemoryStorage();
    const { actions, state, zoomed } = zoomable(storage);
    const stored = new Map(storage.values);
    actions.setZoomedPane("right");
    expect(storage.values).toEqual(stored);

    actions.setActivePage("analysis");
    streamPage(actions, "analysis", 2, ["chart"]);
    expect(zoomed()).toBeNull();
    // The retained snapshot shows its zoom while the page replays.
    actions.setActivePage(MAIN);
    expect(zoomed()).toBe("right");
    streamPage(actions, MAIN, 3, ["left", "right"]);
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
