import { createStore } from "../store";
import {
  EMPTY_LAYOUT,
  type Layout,
  equalizePanes,
  hasPane,
  layoutPaneIds,
  parseLayout,
  placePane,
  reconcileLayout,
  removePane,
  sameLayout,
} from "./layout";
import { parseBoundedPersistedJson } from "../persistenceLimits";
import {
  browserStorage,
  type PersistedStorage,
  tabStorage,
} from "../utils/persisted";
import { ownBytes, sameBytes } from "../utils/sameBytes";
import { shallowArrayEqual } from "../utils/shallowArrayEqual";
import type { Message, ViewportPaneMessage } from "../WebsocketMessages";

/** The pane kind each declaring or content-replacing message makes. */
const PANE_KINDS = {
  ViewportPaneMessage: "empty",
  ViewportEmptyMessage: "empty",
  ViewportImageMessage: "image",
  ViewportMatplotlibMessage: "matplotlib",
  ViewportPlotlyMessage: "plotly",
  ViewportVideoMessage: "video",
  ViewportViserMessage: "viser",
} as const;

/** The wire messages that declare a pane or replace its content. */
export type ViewportPaneCreateMessage = Extract<
  Message,
  { type: keyof typeof PANE_KINDS }
>;

/** A server-declared pane. `refreshPending` marks content older than this
 * browser's latest input bound to it through the `_refresh_*` props. */
type PaneFrom<M extends ViewportPaneCreateMessage> = M extends unknown
  ? {
      kind: (typeof PANE_KINDS)[M["type"]];
      paneId: string;
      props: M["props"] & {
        _refresh_controls?: readonly string[];
        _refresh_revision?: number;
        _refresh_requests?: readonly string[];
      };
      refreshPending?: { requestId: string; minimumRevision: number };
    }
  : never;

export type ViewportPane = PaneFrom<ViewportPaneCreateMessage>;
export type ViewportVideoPane = Extract<ViewportPane, { kind: "video" }>;

export interface ViewportPageState {
  pageId: string;
  name: string;
  isDefault: boolean;
  panes: Record<string, ViewportPane>;
  layout: Layout;
}

export interface ViewportState {
  pages: Record<string, ViewportPageState>;
  pageOrder: string[];
  activePageId: string | null;
  catalogReady: boolean;
  /** This connection's replay of the server's state: `loading` on a first
   * load, which shows no page until it is complete; `refreshing` after a
   * reconnect, which keeps every page as it was while the replay updates it
   * in place; `complete` once the server has replayed all it held. */
  replay: "loading" | "refreshing" | "complete";
  /** Advances whenever a gesture's starting geometry may be gone. */
  interactionEpoch: number;
  /** Each page's zoomed pane, by page ID; the tab keeps it through a page
   * reload. */
  zoomedPanes: Record<string, string>;
}

/** Whether the connection has replayed everything the server held. */
export const isViewportReplayed = (state: ViewportState): boolean =>
  state.replay === "complete";

/** The page this browser shows. */
const activeViewportPage = (
  state: ViewportState,
): ViewportPageState | undefined =>
  state.activePageId === null ? undefined : state.pages[state.activePageId];

/** What an untitled pane of each kind is called, before its number: the
 * Python API's default titles, and "Pane" for an empty pane. */
const KIND_NAMES: Record<ViewportPane["kind"], string> = {
  empty: "Pane",
  image: "Image",
  matplotlib: "Figure",
  plotly: "Plotly",
  video: "Video",
  viser: "Viser",
};

/** A pane's title, or null when it is empty or only whitespace. */
export const paneTitle = (pane: ViewportPane): string | null =>
  pane.props.title.trim() || null;

/** What labels and announcements call each pane of `page`: its title, or its
 * kind and number among the page's panes of that kind, as "Image 2". */
export function paneNames(
  page: ViewportPageState | undefined,
): Record<string, string> {
  // Keyed by pane ID, so without a prototype like the panes themselves.
  const names = Object.create(null) as Record<string, string>;
  const counts = new Map<string, number>();
  for (const [paneId, pane] of Object.entries(page?.panes ?? {})) {
    const kind = KIND_NAMES[pane.kind];
    const number = (counts.get(kind) ?? 0) + 1;
    counts.set(kind, number);
    names[paneId] = paneTitle(pane) ?? `${kind} ${number}`;
  }
  return names;
}

export const samePaneNames = (
  a: Record<string, string>,
  b: Record<string, string>,
) => {
  const ids = Object.keys(a);
  return (
    ids.length === Object.keys(b).length && ids.every((id) => a[id] === b[id])
  );
};

/** `pageId`'s zoomed pane, by default the active page's, while it is still in
 * that page's layout. */
export function zoomedViewportPaneId(
  state: ViewportState,
  pageId: string | null = state.activePageId,
): string | null {
  const page = pageId === null ? undefined : state.pages[pageId];
  const paneId = page && state.zoomedPanes[page.pageId];
  return paneId !== undefined && hasPane(page!.layout, paneId) ? paneId : null;
}

/** Whether the active page, once it shows, lays out a pane. */
export const showsViewportPanes = (state: ViewportState): boolean =>
  state.replay !== "loading" &&
  (activeViewportPage(state)?.layout.root ?? null) !== null;

export const viewportLayoutStorageKey = (
  serverUrl: string,
  workspaceId: string,
  pageId: string,
) =>
  "leika.viewport.layout.v3:" +
  JSON.stringify([serverUrl, workspaceId, pageId]);

export const activeViewportPageStorageKey = (
  serverUrl: string,
  workspaceId: string,
) =>
  "leika.viewport.active-page.v1:" + JSON.stringify([serverUrl, workspaceId]);

export const viewportZoomStorageKey = (
  serverUrl: string,
  workspaceId: string,
) => "leika.viewport.zoom.v1:" + JSON.stringify([serverUrl, workspaceId]);

// Pane IDs are arbitrary strings, so pane records have no prototype.
const paneRecord = (panes: Record<string, ViewportPane> = {}) =>
  Object.assign(Object.create(null) as Record<string, ViewportPane>, panes);

const initialState = (
  interactionEpoch = 0,
  zoomedPanes: Record<string, string> = {},
): ViewportState => ({
  pages: Object.create(null) as Record<string, ViewportPageState>,
  pageOrder: [],
  activePageId: null,
  catalogReady: false,
  replay: "loading",
  interactionEpoch,
  zoomedPanes,
});

function withZoom(
  zoomedPanes: Record<string, string>,
  pageId: string,
  paneId: string | null,
): Record<string, string> {
  const next = { ...zoomedPanes };
  if (paneId === null) delete next[pageId];
  else next[pageId] = paneId;
  return next;
}

/** `pane` with image bytes of its own, reusing `previous`'s when equal. */
function detachImageBytes(
  pane: ViewportPane,
  previous?: ViewportPane,
): ViewportPane {
  if (pane.kind !== "image") return pane;
  const data = ownBytes(
    pane.props._data,
    previous?.kind === "image" ? previous.props._data : undefined,
  );
  return data === pane.props._data
    ? pane
    : { ...pane, props: { ...pane.props, _data: data } };
}

/** Whether two pane values are equal: byte views by their bytes, arrays and
 * records by their entries, where an absent entry equals an undefined one. */
function sameValue(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (typeof a !== "object" || typeof b !== "object" || !a || !b) return false;
  if (ArrayBuffer.isView(a) || ArrayBuffer.isView(b)) {
    return ArrayBuffer.isView(a) && ArrayBuffer.isView(b) && sameBytes(a, b);
  }
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  return [...keys].every((key) =>
    sameValue(Reflect.get(a, key), Reflect.get(b, key)),
  );
}

/** What this connection has said about one page's panes: the IDs of its
 * latest snapshot, and its pane declarations in the order they came, which is
 * the order the server created the panes in. */
interface PageReceived {
  snapshot: Set<string> | null;
  declarations: Map<string, ViewportPaneMessage>;
}

/** Per-viewer page catalog, pane registries, and browser-owned layout store:
 * layouts and the active page in `storage`, zoom in the tab's `tab`. */
export function createViewportState(
  storage: PersistedStorage | null = browserStorage(),
  tab: PersistedStorage | null = tabStorage(),
) {
  const store = createStore(initialState());
  let persistenceServer: string | null = null;
  /** The server and workspace that namespace persisted state, once known. */
  let scope: [server: string, workspace: string] | null = null;
  let preferredPageId: string | null = null;
  const received = new Map<string, PageReceived>();
  const pageReceived = (pageId: string): PageReceived => {
    let page = received.get(pageId);
    if (page === undefined) {
      page = { snapshot: null, declarations: new Map() };
      received.set(pageId, page);
    }
    return page;
  };
  /** The pages as a reconnect found them, while its replay updates them. */
  let retained: Record<string, ViewportPageState> | null = null;
  /** The zoom the tab kept through a page reload, until the replay has laid
   * out the panes it names. */
  let keptZoom: Record<string, string> = {};
  /** `pane`, or the equal pane its page had before a reconnect, so a replay
   * that changes nothing re-renders nothing. */
  const reuse = (pageId: string, pane: ViewportPane): ViewportPane => {
    const before = retained?.[pageId]?.panes[pane.paneId];
    return before !== undefined && sameValue(before, pane) ? before : pane;
  };

  // Storage can be unavailable or full: persisted state is best-effort, and
  // the session keeps working in memory.
  const load = (key: string | null, from = storage): string | null => {
    try {
      return key === null ? null : (from?.getItem(key) ?? null);
    } catch {
      return null;
    }
  };
  const save = (key: string | null, value: string, to = storage): void => {
    try {
      if (key !== null) to?.setItem(key, value);
    } catch {
      // Best-effort.
    }
  };
  const readZoom = (): Record<string, string> => {
    try {
      const stored = load(scope && viewportZoomStorageKey(...scope), tab);
      const zoom = Object(parseBoundedPersistedJson(stored ?? "null"));
      return Object.fromEntries(
        Object.entries(zoom).filter(([, paneId]) => typeof paneId === "string"),
      ) as Record<string, string>;
    } catch {
      return {};
    }
  };
  /** Set the zoom, which the tab keeps. */
  const zoomTo = (
    zoomedPanes: Record<string, string>,
    changes: Partial<ViewportState> = {},
  ): void => {
    save(
      scope && viewportZoomStorageKey(...scope),
      JSON.stringify(zoomedPanes),
      tab,
    );
    store.set({ ...changes, zoomedPanes });
  };
  const layoutKey = (pageId: string) =>
    scope && viewportLayoutStorageKey(...scope, pageId);
  const readLayout = (pageId: string): Layout => {
    try {
      const stored = load(layoutKey(pageId)) ?? "null";
      return parseLayout(parseBoundedPersistedJson(stored));
    } catch {
      return EMPTY_LAYOUT;
    }
  };

  /** Keep the laid-out panes of `pageId` that are visible and, once a
   * snapshot has arrived, in it. An unchanged layout keeps its identity, so
   * content updates do not re-render the workspace. */
  const reconcile = (
    pageId: string,
    layout: Layout,
    panes: Record<string, ViewportPane>,
  ) => {
    const snapshot = received.get(pageId)?.snapshot;
    const visible = layoutPaneIds(layout).filter(
      (id) => (panes[id]?.props.visible ?? true) && (snapshot?.has(id) ?? true),
    );
    const next = reconcileLayout(layout, visible);
    return sameLayout(next, layout) ? layout : next;
  };

  /** `layout` with `paneId`, absent from it, where its declaration says, or
   * without one right of the last pane. */
  const placeDeclared = (
    layout: Layout,
    paneId: string,
    declared?: ViewportPaneMessage,
  ): Layout => {
    const relativeTo = declared?.relative_to ?? null;
    const placed = placePane(
      layout,
      paneId,
      relativeTo,
      declared?.placement ?? "right",
    );
    return equalizePanes(placed, [...(declared?.equalize_group ?? []), paneId]);
  };

  /** `page`'s layout with `paneId` hidden, or shown: in place, at its saved
   * place, else where its declaration says. */
  const showPane = (
    page: ViewportPageState,
    paneId: string,
    visible: boolean,
    declared?: ViewportPaneMessage,
  ): Layout => {
    if (!visible) return removePane(page.layout, paneId);
    if (hasPane(page.layout, paneId)) return page.layout;
    // A page's declaration and empty first snapshot can reach a connected
    // browser before its panes do, so a saved place wins.
    const saved = readLayout(page.pageId);
    if (hasPane(saved, paneId)) return saved;
    return placeDeclared(page.layout, paneId, declared);
  };

  /** `page`'s panes as a browser without a saved arrangement lays them out
   * from the server's replay: each pane created visible where its declaration
   * says, in creation order, then any other visible pane right of the last,
   * as the update that shows it does; hidden panes leave. */
  const declaredLayout = ({ pageId, panes }: ViewportPageState): Layout => {
    let layout = EMPTY_LAYOUT;
    for (const [paneId, declared] of pageReceived(pageId).declarations)
      if (declared.props.visible)
        layout = placeDeclared(layout, paneId, declared);
    for (const [paneId, pane] of Object.entries(panes))
      if (pane.props.visible && !hasPane(layout, paneId))
        layout = placeDeclared(layout, paneId);
    return reconcile(pageId, layout, panes);
  };

  /** Store a page, dropping its zoom once the zoomed pane leaves the layout. */
  const replacePage = (page: ViewportPageState): void => {
    const { pages, zoomedPanes } = store.get();
    const zoomed = zoomedPanes[page.pageId];
    const changes = { pages: { ...pages, [page.pageId]: page } };
    if (zoomed !== undefined && !hasPane(page.layout, zoomed))
      zoomTo(withZoom(zoomedPanes, page.pageId, null), changes);
    else store.set(changes);
  };

  /** The active page while the viewer may act on it: once it has replayed. */
  const actionablePage = () => {
    const state = store.get();
    return isViewportReplayed(state) ? activeViewportPage(state) : undefined;
  };

  const clearPages = (): void => {
    received.clear();
    retained = null;
    keptZoom = {};
    store.set(initialState(store.get().interactionEpoch + 1));
  };

  return {
    store,
    actions: {
      /** Clear the pages and their panes for a new connection; saved layouts
       * stay. */
      clearPages,

      /** Keep every page and pane as they are while a new connection replays
       * them in place. */
      reconnect: () => {
        const state = store.get();
        preferredPageId = state.activePageId ?? preferredPageId;
        received.clear();
        if (state.replay === "complete") retained = state.pages;
        store.set({
          catalogReady: false,
          replay: state.replay === "loading" ? "loading" : "refreshing",
        });
      },

      /** Record that the connection has replayed all the server held. */
      completeReplay: () => {
        retained = null;
        // The zoom a page reload kept returns with the replay's panes.
        const kept = Object.entries(keptZoom);
        keptZoom = {};
        if (kept.length === 0) return store.set({ replay: "complete" });
        const { pages, zoomedPanes } = store.get();
        let zoom = zoomedPanes;
        for (const [pageId, paneId] of kept) {
          const page = pages[pageId];
          if (page !== undefined && hasPane(page.layout, paneId))
            zoom = withZoom(zoom, pageId, paneId);
        }
        zoomTo(zoom, { replay: "complete" });
      },

      setPersistenceServer: (serverUrl: string) => {
        if (persistenceServer === serverUrl) return;
        persistenceServer = serverUrl;
        scope = null;
        preferredPageId = null;
        clearPages();
      },

      setPersistenceWorkspace: (workspaceId: string) => {
        if (persistenceServer === null || scope?.[1] === workspaceId) return;
        scope = [persistenceServer, workspaceId];
        preferredPageId = load(activeViewportPageStorageKey(...scope));
        clearPages();
        keptZoom = readZoom();
      },

      /** Declare a page, or update one a reconnect kept, keeping its panes. */
      addPage: (pageId: string, name: string, isDefault: boolean) => {
        const state = store.get();
        const kept = state.pages[pageId];
        const page =
          kept === undefined
            ? {
                pageId,
                name,
                isDefault,
                panes: paneRecord(),
                layout: readLayout(pageId),
              }
            : kept.name === name && kept.isDefault === isDefault
              ? kept
              : { ...kept, name, isDefault };
        store.set({
          pages: { ...state.pages, [pageId]: page },
          // A page a reconnect replays keeps its place.
          pageOrder: state.pageOrder.includes(pageId)
            ? state.pageOrder
            : [...state.pageOrder, pageId],
          catalogReady: false,
        });
      },

      updatePage: (pageId: string, name: string) => {
        const page = store.get().pages[pageId];
        if (page !== undefined && page.name !== name)
          replacePage({ ...page, name });
      },

      finishPageCatalog: (pageIds: readonly string[]) => {
        const { pages, pageOrder } = store.get();
        // The catalog lists the server's pages in order: any a reconnect kept
        // that the server no longer has go.
        const listed = pageIds.filter((pageId) => pages[pageId] !== undefined);
        if (!shallowArrayEqual(listed, pageOrder)) {
          for (const pageId of pageOrder)
            if (!listed.includes(pageId)) received.delete(pageId);
          store.set({
            pages: Object.fromEntries(
              listed.map((pageId) => [pageId, pages[pageId]]),
            ),
            pageOrder: listed,
          });
        }
        const state = store.get();
        const activePageId =
          [preferredPageId, state.activePageId].find(
            (pageId) => pageId !== null && pageIds.includes(pageId),
          ) ??
          state.pageOrder.find((pageId) => state.pages[pageId]?.isDefault) ??
          pageIds[0] ??
          null;
        store.set({ activePageId, catalogReady: true });
      },

      setActivePage: (pageId: string) => {
        const state = store.get();
        if (state.pages[pageId] === undefined || state.activePageId === pageId)
          return;
        preferredPageId = pageId;
        save(scope && activeViewportPageStorageKey(...scope), pageId);
        store.set({ activePageId: pageId });
      },

      addPane: (message: ViewportPaneCreateMessage) => {
        const page = store.get().pages[message.page_id];
        if (page === undefined) return;
        const { pageId } = page;
        const paneId = message.pane_id;
        const pane = {
          kind: PANE_KINDS[message.type],
          paneId,
          props: message.props,
        } as ViewportPane;
        const { snapshot, declarations } = pageReceived(pageId);
        snapshot?.add(paneId);
        const previous = page.panes[paneId];
        const panes = paneRecord(page.panes);
        panes[paneId] = reuse(pageId, detachImageBytes(pane, previous));
        // Only a declaration carries a placement; content for a pane the
        // layout lacks goes right of the last pane.
        const declared =
          message.type === "ViewportPaneMessage" ? message : undefined;
        if (declared !== undefined) declarations.set(paneId, declared);
        // New content for a pane that stays as visible leaves the layout.
        const layout =
          previous?.props.visible === pane.props.visible
            ? page.layout
            : reconcile(
                pageId,
                showPane(page, paneId, pane.props.visible, declared),
                panes,
              );
        replacePage({ ...page, panes, layout });
      },

      /** Mark the active page's panes bound to GUI input `uuid` as awaiting
       * the content that answers `requestId`. Returns whether any was. */
      invalidateForInput: (uuid: string, requestId: string): boolean => {
        const page = activeViewportPage(store.get());
        if (page === undefined) return false;
        const panes = paneRecord(page.panes);
        let changed = false;
        for (const [paneId, pane] of Object.entries(panes)) {
          if (!pane.props._refresh_controls?.includes(uuid)) continue;
          const minimumRevision = pane.props._refresh_revision ?? 0;
          panes[paneId] = {
            ...pane,
            refreshPending: { requestId, minimumRevision },
          };
          changed = true;
        }
        if (changed) replacePage({ ...page, panes });
        return changed;
      },

      updatePane: (
        pageId: string,
        paneId: string,
        updates: Partial<ViewportPane["props"]>,
      ) => {
        const page = store.get().pages[pageId];
        const pane = page?.panes[paneId];
        if (page === undefined || pane === undefined) return;
        // While a refresh is pending, only an update carrying its receipt
        // applies, and settles it; otherwise no revision older than the last
        // one applies.
        const pending = pane.refreshPending;
        if (
          (pending !== undefined &&
            !updates._refresh_requests?.includes(pending.requestId)) ||
          (updates._refresh_revision ?? 0) <
            (pending?.minimumRevision ?? pane.props._refresh_revision ?? 0)
        )
          return;
        if (
          pending === undefined &&
          Object.entries(updates).every(([key, value]) =>
            Object.is(Reflect.get(pane.props, key), value),
          )
        )
          return;
        const updated = detachImageBytes(
          {
            ...pane,
            props: { ...pane.props, ...updates },
            refreshPending: undefined,
          } as ViewportPane,
          pane,
        );
        const panes = paneRecord(page.panes);
        panes[paneId] = reuse(pageId, updated);
        const visible = updated.props.visible;
        const layout =
          visible === pane.props.visible
            ? page.layout
            : reconcile(pageId, showPane(page, paneId, visible), panes);
        replacePage({ ...page, panes, layout });
      },

      removePane: (pageId: string, paneId: string) => {
        const page = store.get().pages[pageId];
        if (page === undefined) return;
        const panes = paneRecord(page.panes);
        delete panes[paneId];
        const { snapshot, declarations } = pageReceived(pageId);
        snapshot?.delete(paneId);
        declarations.delete(paneId);
        const layout = reconcile(
          pageId,
          removePane(page.layout, paneId),
          panes,
        );
        replacePage({ ...page, panes, layout });
      },

      setPaneSnapshot: (pageId: string, paneIds: readonly string[]) => {
        const page = store.get().pages[pageId];
        if (page === undefined) return;
        const pageState = pageReceived(pageId);
        const first = pageState.snapshot === null;
        const ids = new Set(paneIds);
        pageState.snapshot = ids;
        const panes = paneRecord(page.panes);
        for (const paneId of Object.keys(panes))
          if (!ids.has(paneId)) {
            delete panes[paneId];
            pageState.declarations.delete(paneId);
          }
        const layout = reconcile(pageId, page.layout, panes);
        // A new page's empty first snapshot precedes its panes: keep the saved
        // arrangement for them. Later snapshots prune it after real removals.
        if (!(first && ids.size === 0))
          save(layoutKey(pageId), JSON.stringify(layout));
        replacePage({ ...page, panes, layout });
      },

      commitUserLayout: (rawLayout: Layout) => {
        const page = actionablePage();
        if (page === undefined) return;
        const layout = reconcile(page.pageId, rawLayout, page.panes);
        if (sameLayout(layout, page.layout)) return;
        save(layoutKey(page.pageId), JSON.stringify(layout));
        replacePage({ ...page, layout });
      },

      /** Return the active page's panes to where a browser without a saved
       * arrangement would put them, save that in place of the viewer's
       * arrangement, and restore a zoomed pane. */
      resetLayout: () => {
        const page = actionablePage();
        if (page === undefined) return;
        const state = store.get();
        const layout = declaredLayout(page);
        save(layoutKey(page.pageId), JSON.stringify(layout));
        // A new epoch cancels any gesture in flight, as zoom's does.
        zoomTo(withZoom(state.zoomedPanes, page.pageId, null), {
          pages: sameLayout(layout, page.layout)
            ? state.pages
            : { ...state.pages, [page.pageId]: { ...page, layout } },
          interactionEpoch: state.interactionEpoch + 1,
        });
      },

      /** Zoom a pane of the active page, or restore it with `null`. */
      setZoomedPane: (paneId: string | null) => {
        const page = actionablePage();
        if (page === undefined) return;
        if (paneId !== null && !hasPane(page.layout, paneId)) return;
        const state = store.get();
        if ((state.zoomedPanes[page.pageId] ?? null) === paneId) return;
        // A new epoch cancels any gesture in flight: the geometry it started
        // from is no longer on screen.
        zoomTo(withZoom(state.zoomedPanes, page.pageId, paneId), {
          interactionEpoch: state.interactionEpoch + 1,
        });
      },
    },
  };
}

export type ViewportSession = ReturnType<typeof createViewportState>;
