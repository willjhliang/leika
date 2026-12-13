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
import { browserStorage, type PersistedStorage } from "../utils/persisted";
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

/** Props whose update is new content, answering any pending refresh. */
const CONTENT_PROPS = ["_data", "_svg", "_plotly_json_str", "_url"];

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
  /** The active page's generation this browser subscribed to. Pane messages
   * apply from `streaming` on, and the page shows once `ready`. */
  stream: {
    generation: number;
    phase: "subscribed" | "streaming" | "ready";
  } | null;
  /** A snapshot kept on screen until the active page's stream is ready. */
  transitionPage: ViewportPageState | null;
  /** The last page shown, never the active one, kept so switching back
   * shows it at once while it revalidates. */
  warmPage: ViewportPageState | null;
  /** Advances whenever a gesture's starting geometry may be gone. */
  interactionEpoch: number;
  /** Each page's zoomed pane, by page ID. Session state, never persisted. */
  zoomedPanes: Record<string, string>;
}

/** Whether the active page's complete live generation is on screen. */
export const isViewportPageReady = (state: ViewportState): boolean =>
  state.stream?.phase === "ready";

/** The page on screen: the retained snapshot, else the active page once its
 * stream is complete. An incomplete stream never shows partial content. */
export const displayedViewportPage = (
  state: ViewportState,
): ViewportPageState | undefined =>
  state.transitionPage ??
  (isViewportPageReady(state) ? state.pages[state.activePageId!] : undefined);

/** `paneId` of `pageId` while that page is on screen, so a pane host left
 * from the previous page never draws the new page's pane of the same ID. */
export function displayedViewportPane(
  state: ViewportState,
  pageId: string | null,
  paneId: string,
): ViewportPane | undefined {
  const page = displayedViewportPage(state);
  return page?.pageId === pageId ? page.panes[paneId] : undefined;
}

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

/** The displayed page's zoomed pane, while it is still in that page's layout. */
export function zoomedViewportPaneId(state: ViewportState): string | null {
  const page = displayedViewportPage(state);
  const paneId = page && state.zoomedPanes[page.pageId];
  return paneId !== undefined && hasPane(page!.layout, paneId) ? paneId : null;
}

/** Whether the displayed page lays out a pane. The page a switch or reconnect
 * keeps on screen counts, so what offers to reset the panes does not blink
 * out while the next page streams. */
export const showsViewportPanes = (state: ViewportState): boolean =>
  (displayedViewportPage(state)?.layout.root ?? null) !== null;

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
  stream: null,
  transitionPage: null,
  warmPage: null,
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

/** Copy new image bytes out of their websocket frame, which they would
 * otherwise keep alive; bytes already copied are reused. */
function detachImageBytes(
  pane: ViewportPane,
  previous?: ViewportPane,
): ViewportPane {
  if (
    pane.kind !== "image" ||
    (previous?.kind === "image" && pane.props._data === previous.props._data)
  )
    return pane;
  return { ...pane, props: { ...pane.props, _data: pane.props._data.slice() } };
}

/** Per-viewer page catalog, pane registries, and browser-owned layout store. */
export function createViewportState(
  storage: PersistedStorage | null = browserStorage(),
) {
  const store = createStore(initialState());
  let persistenceServer: string | null = null;
  /** The server and workspace that namespace persisted state, once known. */
  let scope: [server: string, workspace: string] | null = null;
  let preferredPageId: string | null = null;
  /** The pane IDs of the active page's latest snapshot in this stream. */
  let snapshot: Set<string> | null = null;
  /** The active page's pane declarations in this stream, in the order they
   * came, which is the order the server created the panes in. */
  const declarations = new Map<string, ViewportPaneMessage>();
  /** Forget the active page's stream: its panes are about to start over. */
  const forgetStream = () => {
    snapshot = null;
    declarations.clear();
  };

  // Storage can be unavailable or full: persisted state is best-effort, and
  // the session keeps working in memory.
  const load = (key: string | null): string | null => {
    try {
      return key === null ? null : (storage?.getItem(key) ?? null);
    } catch {
      return null;
    }
  };
  const save = (key: string | null, value: string): void => {
    try {
      if (key !== null) storage?.setItem(key, value);
    } catch {
      // Best-effort.
    }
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

  /** Keep the laid-out panes that are visible and, once a snapshot has
   * arrived, in it. An unchanged layout keeps its identity, so streamed
   * content does not re-render the workspace. */
  const reconcile = (layout: Layout, panes: Record<string, ViewportPane>) => {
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

  /** The active page's `panes` as a browser without a saved arrangement lays
   * them out from the server's replay: each pane created visible where its
   * declaration says, in creation order, then any other visible pane right of
   * the last, as the update that shows it does; hidden panes leave. */
  const declaredLayout = (panes: Record<string, ViewportPane>): Layout => {
    let layout = EMPTY_LAYOUT;
    for (const [paneId, declared] of declarations)
      if (declared.props.visible)
        layout = placeDeclared(layout, paneId, declared);
    for (const [paneId, pane] of Object.entries(panes))
      if (pane.props.visible && !hasPane(layout, paneId))
        layout = placeDeclared(layout, paneId);
    return reconcile(layout, panes);
  };

  /** Store a page, dropping its zoom once the zoomed pane leaves the layout. */
  const replacePage = (page: ViewportPageState): void => {
    const { pages, zoomedPanes } = store.get();
    const zoomed = zoomedPanes[page.pageId];
    store.set({
      pages: { ...pages, [page.pageId]: page },
      ...(zoomed !== undefined &&
        !hasPane(page.layout, zoomed) && {
          zoomedPanes: withZoom(zoomedPanes, page.pageId, null),
        }),
    });
  };

  /** `pageId`'s page while its stream accepts pane messages, so frames from
   * a superseded page or generation are ignored. */
  const streamedPage = (pageId: string) => {
    const { stream, activePageId, pages } = store.get();
    const accepting = stream !== null && stream.phase !== "subscribed";
    return accepting && activePageId === pageId ? pages[pageId] : undefined;
  };

  /** The subscribed stream, if it is `pageId`'s `generation`. */
  const matchingStream = (pageId: string, generation: number) => {
    const { stream, activePageId } = store.get();
    return activePageId === pageId && stream?.generation === generation
      ? stream
      : null;
  };

  /** Start the active page over: every page's panes cleared (layouts stay)
   * and gestures cancelled, ahead of a new stream. */
  const restart = (changes: Partial<ViewportState>): void => {
    const state = store.get();
    const pages = Object.create(null) as Record<string, ViewportPageState>;
    for (const [pageId, page] of Object.entries(state.pages))
      pages[pageId] = { ...page, panes: paneRecord() };
    forgetStream();
    store.set({
      pages,
      stream: null,
      interactionEpoch: state.interactionEpoch + 1,
      ...changes,
    });
  };

  const clearPages = (): void => {
    forgetStream();
    store.set(initialState(store.get().interactionEpoch + 1));
  };

  return {
    store,
    actions: {
      /** Clear the pages and their panes for a new connection; saved layouts
       * stay. */
      clearPages,

      /** Retain the displayed page and the page catalog while a connection
       * replays them. */
      reconnect: () => {
        const state = store.get();
        preferredPageId = state.activePageId ?? preferredPageId;
        // One snapshot stays on screen until a complete stream replaces it.
        restart({
          catalogReady: false,
          transitionPage: displayedViewportPage(state) ?? null,
          warmPage: null,
        });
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
      },

      addPage: (pageId: string, name: string, isDefault: boolean) => {
        const state = store.get();
        if (state.activePageId === pageId) forgetStream();
        const layout = readLayout(pageId);
        store.set({
          pages: {
            ...state.pages,
            [pageId]: { pageId, name, isDefault, panes: paneRecord(), layout },
          },
          // A page a reconnect replays keeps its place.
          pageOrder: state.pageOrder.includes(pageId)
            ? state.pageOrder
            : [...state.pageOrder, pageId],
          catalogReady: false,
        });
      },

      updatePage: (pageId: string, name: string) => {
        const state = store.get();
        const rename = (page: ViewportPageState | null) =>
          page?.pageId === pageId && page.name !== name
            ? { ...page, name }
            : page;
        const page = rename(state.pages[pageId] ?? null);
        store.set({
          pages:
            page === null || page === state.pages[pageId]
              ? state.pages
              : { ...state.pages, [pageId]: page },
          warmPage: rename(state.warmPage),
          transitionPage: rename(state.transitionPage),
        });
      },

      finishPageCatalog: (pageIds: readonly string[]) => {
        const { pages, pageOrder } = store.get();
        // The catalog lists the server's pages in order: any a reconnect kept
        // that the server no longer has go.
        const listed = pageIds.filter((pageId) => pages[pageId] !== undefined);
        if (!shallowArrayEqual(listed, pageOrder))
          store.set({
            pages: Object.fromEntries(
              listed.map((pageId) => [pageId, pages[pageId]]),
            ),
            pageOrder: listed,
          });
        const state = store.get();
        const activePageId =
          [preferredPageId, state.activePageId].find(
            (pageId) => pageId !== null && pageIds.includes(pageId),
          ) ??
          state.pageOrder.find((pageId) => state.pages[pageId]?.isDefault) ??
          pageIds[0] ??
          null;
        if (activePageId === state.activePageId)
          store.set({ catalogReady: true });
        else
          restart({
            activePageId,
            warmPage: null,
            transitionPage: null,
            catalogReady: true,
          });
      },

      beginPageSubscription: (pageId: string, generation: number) => {
        const state = store.get();
        if (
          state.activePageId !== pageId ||
          state.pages[pageId] === undefined ||
          matchingStream(pageId, generation) !== null
        )
          return;
        restart({
          // A ready page stays on screen while its new generation streams.
          transitionPage:
            state.transitionPage ??
            (isViewportPageReady(state) ? state.pages[pageId] : null),
          stream: { generation, phase: "subscribed" },
        });
      },

      beginPageStream: (pageId: string, generation: number) => {
        if (matchingStream(pageId, generation)?.phase === "subscribed")
          store.set({ stream: { generation, phase: "streaming" } });
      },

      finishPageStream: (pageId: string, generation: number) => {
        const state = store.get();
        const stream = matchingStream(pageId, generation);
        if (stream === null || stream.phase === "subscribed") return;
        // The outgoing page, if another, becomes the warm one.
        const outgoing = state.transitionPage;
        store.set({
          warmPage:
            outgoing !== null && outgoing.pageId !== pageId
              ? outgoing
              : state.warmPage,
          transitionPage: null,
          stream: { generation, phase: "ready" },
          interactionEpoch: state.interactionEpoch + 1,
        });
      },

      setActivePage: (pageId: string) => {
        const state = store.get();
        if (state.pages[pageId] === undefined || state.activePageId === pageId)
          return;
        // A cached target shows at once while it revalidates; otherwise the
        // page on screen stays until the target's stream is ready.
        const displayed = displayedViewportPage(state) ?? null;
        const cached =
          [state.transitionPage, state.warmPage].find(
            (page) => page?.pageId === pageId,
          ) ?? null;
        const outgoing =
          [displayed, state.warmPage].find(
            (page) => page !== null && page.pageId !== pageId,
          ) ?? null;
        preferredPageId = pageId;
        save(scope && activeViewportPageStorageKey(...scope), pageId);
        restart({
          activePageId: pageId,
          warmPage: cached && outgoing,
          transitionPage: cached ?? displayed,
        });
      },

      addPane: (message: ViewportPaneCreateMessage) => {
        const page = streamedPage(message.page_id);
        if (page === undefined) return;
        const paneId = message.pane_id;
        const pane = {
          kind: PANE_KINDS[message.type],
          paneId,
          props: message.props,
        } as ViewportPane;
        snapshot?.add(paneId);
        const panes = paneRecord(page.panes);
        panes[paneId] = detachImageBytes(pane, page.panes[paneId]);
        // Only a declaration carries a placement; content for a pane the
        // layout lacks goes right of the last pane.
        const declared =
          message.type === "ViewportPaneMessage" ? message : undefined;
        if (declared !== undefined) declarations.set(paneId, declared);
        const layout = showPane(page, paneId, pane.props.visible, declared);
        replacePage({ ...page, panes, layout: reconcile(layout, panes) });
      },

      /** Mark the displayed panes bound to GUI input `uuid` as awaiting the
       * content that answers `requestId`. Returns whether any was. */
      invalidateForInput: (uuid: string, requestId: string): boolean => {
        const state = store.get();
        const displayed = displayedViewportPage(state);
        const page = displayed && state.pages[displayed.pageId];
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
        const page = streamedPage(pageId);
        const pane = page?.panes[paneId];
        if (page === undefined || pane === undefined) return;
        // While a refresh is pending, only content answering its request is
        // current; otherwise no revision older than the last one applies.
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
        const hasContent = CONTENT_PROPS.some((key) => key in updates);
        const updated = detachImageBytes(
          {
            ...pane,
            props: { ...pane.props, ...updates },
            refreshPending: hasContent ? undefined : pending,
          } as ViewportPane,
          pane,
        );
        const panes = paneRecord(page.panes);
        panes[paneId] = updated;
        const visible = updated.props.visible;
        const layout =
          visible === pane.props.visible
            ? page.layout
            : reconcile(showPane(page, paneId, visible), panes);
        replacePage({ ...page, panes, layout });
      },

      removePane: (pageId: string, paneId: string) => {
        const page = streamedPage(pageId);
        if (page === undefined) return;
        const panes = paneRecord(page.panes);
        delete panes[paneId];
        snapshot?.delete(paneId);
        declarations.delete(paneId);
        const layout = reconcile(removePane(page.layout, paneId), panes);
        replacePage({ ...page, panes, layout });
      },

      setPaneSnapshot: (pageId: string, paneIds: readonly string[]) => {
        const page = streamedPage(pageId);
        if (page === undefined) return;
        const first = snapshot === null;
        const ids = new Set(paneIds);
        snapshot = ids;
        const panes = paneRecord(page.panes);
        for (const paneId of Object.keys(panes))
          if (!ids.has(paneId)) {
            delete panes[paneId];
            declarations.delete(paneId);
          }
        const layout = reconcile(page.layout, panes);
        // A new page's empty first snapshot precedes its panes: keep the saved
        // arrangement for them. Later snapshots prune it after real removals.
        if (!(first && ids.size === 0))
          save(layoutKey(pageId), JSON.stringify(layout));
        replacePage({ ...page, panes, layout });
      },

      commitUserLayout: (rawLayout: Layout) => {
        const state = store.get();
        if (!isViewportPageReady(state)) return;
        const page = state.pages[state.activePageId!];
        const layout = reconcile(rawLayout, page.panes);
        if (sameLayout(layout, page.layout)) return;
        save(layoutKey(page.pageId), JSON.stringify(layout));
        replacePage({ ...page, layout });
      },

      /** Return the ready active page's panes to where a browser without a
       * saved arrangement would put them, save that in place of the viewer's
       * arrangement, and restore a zoomed pane. */
      resetLayout: () => {
        const state = store.get();
        if (!isViewportPageReady(state)) return;
        const page = state.pages[state.activePageId!];
        const layout = declaredLayout(page.panes);
        save(layoutKey(page.pageId), JSON.stringify(layout));
        // A new epoch cancels any gesture in flight, as zoom's does.
        store.set({
          pages: sameLayout(layout, page.layout)
            ? state.pages
            : { ...state.pages, [page.pageId]: { ...page, layout } },
          zoomedPanes: withZoom(state.zoomedPanes, page.pageId, null),
          interactionEpoch: state.interactionEpoch + 1,
        });
      },

      /** Zoom a pane of the ready active page, or restore it with `null`. */
      setZoomedPane: (paneId: string | null) => {
        const state = store.get();
        if (!isViewportPageReady(state)) return;
        const pageId = state.activePageId!;
        if (paneId !== null && !hasPane(state.pages[pageId].layout, paneId))
          return;
        if ((state.zoomedPanes[pageId] ?? null) === paneId) return;
        // A new epoch cancels any gesture in flight: the geometry it started
        // from is no longer on screen.
        store.set({
          zoomedPanes: withZoom(state.zoomedPanes, pageId, paneId),
          interactionEpoch: state.interactionEpoch + 1,
        });
      },
    },
  };
}

export type ViewportSession = ReturnType<typeof createViewportState>;
