import React from "react";

import { createStore } from "../store";
import {
  EMPTY_VIEWPORT_LAYOUT,
  ViewportLayout,
  collectViewportPaneIds,
  equalizeViewportPanes,
  hasViewportPane,
  normalizeViewportLayout,
  placeViewportPane,
  reconcileViewportLayout,
  removeViewportPane,
  sameViewportLayout,
} from "./layoutModel";
import { parseBoundedPersistedJson } from "../persistenceLimits";
import { browserStorage, type PersistedStorage } from "../utils/persisted";
import type { Message } from "../WebsocketMessages";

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

/** A server-declared pane. Updates from GUI inputs bound to it add the
 * `_refresh_*` props; `refreshPending` marks content older than this
 * browser's latest such input. */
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
  layout: ViewportLayout;
}

export interface ViewportState {
  pages: Record<string, ViewportPageState>;
  pageOrder: string[];
  activePageId: string | null;
  /** The last page shown, never the active one, kept so switching back
   * shows it at once while it revalidates. */
  warmPage: ViewportPageState | null;
  /** A snapshot kept on screen while the active page streams. */
  transitionPage: ViewportPageState | null;
  catalogReady: boolean;
  /** The active page's generation this browser subscribed to. Pane messages
   * apply while it is `accepting`; it is `ready` once complete. */
  pageStream: {
    pageId: string;
    generation: number;
    accepting: boolean;
    ready: boolean;
  } | null;
  /** Advances whenever a gesture's starting geometry may be gone. */
  interactionEpoch: number;
  /** Each page's zoomed pane, by page ID. Session state, never persisted. */
  zoomedPanes: Record<string, string>;
}

/** Whether the active page's complete live generation is on screen, and so
 * may accept interaction. */
export function isViewportPageReady(state: ViewportState): boolean {
  return state.transitionPage === null && state.pageStream?.ready === true;
}

/** The page on screen: the retained snapshot, else the active page once its
 * stream is complete. An incomplete stream never shows partial content. */
export function displayedViewportPage(
  state: ViewportState,
): ViewportPageState | undefined {
  if (state.transitionPage !== null) return state.transitionPage;
  return isViewportPageReady(state)
    ? state.pages[state.pageStream!.pageId]
    : undefined;
}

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

/** The displayed page's zoomed pane, while it is still in that page's layout. */
export function zoomedViewportPaneId(state: ViewportState): string | null {
  const page = displayedViewportPage(state);
  if (page === undefined) return null;
  const paneId = state.zoomedPanes[page.pageId];
  return paneId !== undefined && hasViewportPane(page.layout, paneId)
    ? paneId
    : null;
}

export function viewportLayoutStorageKey(
  serverUrl: string,
  workspaceId: string,
  pageId: string,
): string {
  return (
    "leika.viewport.layout.v3:" +
    JSON.stringify([serverUrl, workspaceId, pageId])
  );
}

export function activeViewportPageStorageKey(
  serverUrl: string,
  workspaceId: string,
): string {
  return (
    "leika.viewport.active-page.v1:" + JSON.stringify([serverUrl, workspaceId])
  );
}

// Pane IDs are arbitrary strings, so pane records have no prototype.
function paneRecord(
  panes: Record<string, ViewportPane> = {},
): Record<string, ViewportPane> {
  return Object.assign(
    Object.create(null) as Record<string, ViewportPane>,
    panes,
  );
}

function initialState(
  interactionEpoch = 0,
  zoomedPanes: Record<string, string> = {},
): ViewportState {
  return {
    pages: Object.create(null) as Record<string, ViewportPageState>,
    pageOrder: [],
    activePageId: null,
    warmPage: null,
    transitionPage: null,
    catalogReady: false,
    pageStream: null,
    interactionEpoch,
    zoomedPanes,
  };
}

function withZoomedPane(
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
  let preferredActivePageId: string | null = null;
  // Each page's pane IDs from its latest snapshot, from the first one on.
  const snapshots = new Map<string, Set<string>>();

  // Storage can be unavailable or full: persisted state is best-effort, and
  // the session keeps working in memory.
  const load = (key: string | null): string | null => {
    if (storage === null || key === null) return null;
    try {
      return storage.getItem(key);
    } catch {
      return null;
    }
  };
  const save = (key: string | null, value: string): void => {
    if (storage === null || key === null) return;
    try {
      storage.setItem(key, value);
    } catch {
      // Best-effort.
    }
  };
  const layoutKey = (pageId: string): string | null =>
    scope === null ? null : viewportLayoutStorageKey(...scope, pageId);

  const readLayout = (pageId: string): ViewportLayout => {
    const serialized = load(layoutKey(pageId));
    if (serialized === null) return EMPTY_VIEWPORT_LAYOUT;
    try {
      return normalizeViewportLayout(parseBoundedPersistedJson(serialized));
    } catch {
      return EMPTY_VIEWPORT_LAYOUT;
    }
  };

  /** Empty every page's panes ahead of a new stream; layouts stay. */
  const clearPageModels = (
    pages: Record<string, ViewportPageState>,
  ): Record<string, ViewportPageState> => {
    snapshots.clear();
    const cleared = Object.create(null) as Record<string, ViewportPageState>;
    for (const [pageId, page] of Object.entries(pages))
      cleared[pageId] = { ...page, panes: paneRecord() };
    return cleared;
  };

  /** Keep the laid-out panes that are visible and, once a snapshot has
   * arrived, in it. */
  const reconcileLayout = (
    pageId: string,
    layout: ViewportLayout,
    panes: Record<string, ViewportPane>,
  ): ViewportLayout => {
    const known = snapshots.get(pageId);
    return reconcileViewportLayout(
      layout,
      collectViewportPaneIds(layout).filter(
        (paneId) =>
          (panes[paneId]?.props.visible ?? true) &&
          (known === undefined || known.has(paneId)),
      ),
    );
  };

  /** Store a page, dropping its zoom once the zoomed pane leaves the layout. */
  const replacePage = (page: ViewportPageState): void => {
    const state = store.get();
    const zoomed = state.zoomedPanes[page.pageId];
    const pages = { ...state.pages, [page.pageId]: page };
    if (zoomed === undefined || hasViewportPane(page.layout, zoomed)) {
      store.set({ pages });
      return;
    }
    store.set({
      pages,
      zoomedPanes: withZoomedPane(state.zoomedPanes, page.pageId, null),
    });
  };

  /** Pane messages apply only to the page stream this browser subscribed to,
   * so frames from a superseded page or generation are ignored. */
  const streamedPage = (pageId: string): ViewportPageState | undefined => {
    const { pageStream, pages } = store.get();
    return pageStream?.accepting && pageStream.pageId === pageId
      ? pages[pageId]
      : undefined;
  };

  /** The subscribed stream, if it is `pageId`'s `generation`. */
  const matchingStream = (pageId: string, generation: number) => {
    const stream = store.get().pageStream;
    return stream?.pageId === pageId && stream.generation === generation
      ? stream
      : null;
  };

  const clearPages = (): void => {
    snapshots.clear();
    store.set(initialState(store.get().interactionEpoch + 1));
  };

  return {
    store,
    actions: {
      /** Clear pane contents for a new connection while retaining browser
       * layout. */
      resetPanes: clearPages,

      /** Retain the displayed page while a connection replays its catalog. */
      reconnect: () => {
        const state = store.get();
        // One snapshot stays on screen until a complete stream replaces it.
        const transitionPage = displayedViewportPage(state) ?? null;
        preferredActivePageId = state.activePageId ?? preferredActivePageId;
        snapshots.clear();
        store.set({
          ...initialState(state.interactionEpoch + 1, state.zoomedPanes),
          activePageId: state.activePageId,
          transitionPage,
        });
      },

      setPersistenceServer: (serverUrl: string) => {
        if (persistenceServer === serverUrl) return;
        persistenceServer = serverUrl;
        scope = null;
        preferredActivePageId = null;
        clearPages();
      },

      setPersistenceWorkspace: (workspaceId: string) => {
        if (persistenceServer === null || scope?.[1] === workspaceId) return;
        scope = [persistenceServer, workspaceId];
        preferredActivePageId = load(activeViewportPageStorageKey(...scope));
        clearPages();
      },

      addPage: (pageId: string, name: string, isDefault: boolean) => {
        const state = store.get();
        snapshots.delete(pageId);
        store.set({
          pages: {
            ...state.pages,
            [pageId]: {
              pageId,
              name,
              isDefault,
              panes: paneRecord(),
              layout: readLayout(pageId),
            },
          },
          pageOrder: [...state.pageOrder, pageId],
          catalogReady: false,
        });
      },

      updatePage: (pageId: string, name: string) => {
        const state = store.get();
        const renamed = (
          page: ViewportPageState | null,
        ): ViewportPageState | null =>
          page?.pageId === pageId && page.name !== name
            ? { ...page, name }
            : page;
        const page = renamed(state.pages[pageId] ?? null);
        store.set({
          pages:
            page === null || page === state.pages[pageId]
              ? state.pages
              : { ...state.pages, [pageId]: page },
          warmPage: renamed(state.warmPage),
          transitionPage: renamed(state.transitionPage),
        });
      },

      finishPageCatalog: (pageIds: readonly string[]) => {
        const state = store.get();
        const defaultPageId = state.pageOrder.find(
          (pageId) => state.pages[pageId]?.isDefault,
        );
        const activePageId =
          [preferredActivePageId, state.activePageId].find(
            (pageId) => pageId !== null && pageIds.includes(pageId),
          ) ??
          defaultPageId ??
          pageIds[0] ??
          null;
        if (activePageId === state.activePageId) {
          store.set({ catalogReady: true });
          return;
        }
        store.set({
          pages: clearPageModels(state.pages),
          activePageId,
          warmPage: null,
          transitionPage: null,
          catalogReady: true,
          pageStream: null,
          interactionEpoch: state.interactionEpoch + 1,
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
        store.set({
          pages: clearPageModels(state.pages),
          // A ready page stays on screen while its new generation streams.
          transitionPage:
            state.transitionPage ??
            (isViewportPageReady(state) ? state.pages[pageId] : null),
          pageStream: { pageId, generation, accepting: false, ready: false },
          interactionEpoch: state.interactionEpoch + 1,
        });
      },

      beginPageStream: (pageId: string, generation: number) => {
        const stream = matchingStream(pageId, generation);
        if (stream === null || stream.accepting) return;
        store.set({ pageStream: { ...stream, accepting: true } });
      },

      finishPageStream: (pageId: string, generation: number) => {
        const state = store.get();
        const stream = matchingStream(pageId, generation);
        if (stream === null || !stream.accepting) return;
        // The outgoing page, if another, becomes the warm one.
        const outgoing = state.transitionPage;
        store.set({
          warmPage:
            outgoing !== null && outgoing.pageId !== pageId
              ? outgoing
              : state.warmPage,
          transitionPage: null,
          pageStream: { ...stream, ready: true },
          interactionEpoch: state.interactionEpoch + 1,
        });
      },

      setActivePage: (pageId: string) => {
        const state = store.get();
        if (state.pages[pageId] === undefined || state.activePageId === pageId)
          return;
        // A recently shown target shows at once while it revalidates, and the
        // page on screen becomes the warm one. Otherwise the page on screen
        // stays until the target's stream is ready.
        const displayed = displayedViewportPage(state) ?? null;
        const cached =
          [state.transitionPage, state.warmPage].find(
            (page) => page?.pageId === pageId,
          ) ?? null;
        const warmPage =
          cached === null
            ? null
            : ([displayed, state.warmPage].find(
                (page) => page !== null && page.pageId !== pageId,
              ) ?? null);
        preferredActivePageId = pageId;
        save(scope && activeViewportPageStorageKey(...scope), pageId);
        store.set({
          pages: clearPageModels(state.pages),
          activePageId: pageId,
          warmPage,
          transitionPage: cached ?? displayed,
          pageStream: null,
          interactionEpoch: state.interactionEpoch + 1,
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
        snapshots.get(page.pageId)?.add(paneId);
        const panes = paneRecord(page.panes);
        panes[paneId] = detachImageBytes(pane, page.panes[paneId]);

        let layout = page.layout;
        if (!pane.props.visible) {
          layout = removeViewportPane(layout, paneId);
        } else if (!hasViewportPane(layout, paneId)) {
          const savedLayout = readLayout(page.pageId);
          if (hasViewportPane(savedLayout, paneId)) {
            // A page's declaration and empty first snapshot can reach a
            // connected browser before its panes do. Recover each arriving
            // pane's saved place instead of the creation-time placement.
            layout = savedLayout;
          } else {
            // Only a declaration carries a placement; content for a pane the
            // layout lacks goes right of the last pane.
            const declared =
              message.type === "ViewportPaneMessage" ? message : null;
            layout = placeViewportPane(
              layout,
              paneId,
              declared?.relative_to ?? null,
              declared?.placement ?? "right",
            );
            layout = equalizeViewportPanes(layout, [
              ...(declared?.equalize_group ?? []),
              paneId,
            ]);
          }
        }
        replacePage({
          ...page,
          panes,
          layout: reconcileLayout(page.pageId, layout, panes),
        });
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
          panes[paneId] = {
            ...pane,
            refreshPending: {
              requestId,
              minimumRevision: pane.props._refresh_revision ?? 0,
            },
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
        const hasContent = ["_data", "_svg", "_plotly_json_str", "_url"].some(
          (key) => Object.hasOwn(updates, key),
        );
        const panes = paneRecord(page.panes);
        const updatedPane = detachImageBytes(
          {
            ...pane,
            props: { ...pane.props, ...updates },
            refreshPending: hasContent ? undefined : pending,
          } as ViewportPane,
          pane,
        );
        panes[paneId] = updatedPane;
        let layout = page.layout;
        if (updatedPane.props.visible !== pane.props.visible) {
          if (updatedPane.props.visible) {
            const savedLayout = readLayout(page.pageId);
            layout = hasViewportPane(savedLayout, paneId)
              ? savedLayout
              : placeViewportPane(layout, paneId, null, "right");
          } else {
            layout = removeViewportPane(layout, paneId);
          }
          layout = reconcileLayout(pageId, layout, panes);
        }
        replacePage({ ...page, panes, layout });
      },

      removePane: (pageId: string, paneId: string) => {
        const page = streamedPage(pageId);
        if (page === undefined) return;
        const panes = paneRecord(page.panes);
        delete panes[paneId];
        snapshots.get(pageId)?.delete(paneId);
        replacePage({
          ...page,
          panes,
          layout: reconcileLayout(
            pageId,
            removeViewportPane(page.layout, paneId),
            panes,
          ),
        });
      },

      setPaneSnapshot: (pageId: string, paneIds: readonly string[]) => {
        const page = streamedPage(pageId);
        if (page === undefined) return;
        const firstSnapshot = !snapshots.has(pageId);
        const ids = new Set(paneIds);
        snapshots.set(pageId, ids);
        const panes = paneRecord(page.panes);
        for (const paneId of Object.keys(panes)) {
          if (!ids.has(paneId)) delete panes[paneId];
        }
        const layout = reconcileLayout(pageId, page.layout, panes);
        // A new page's empty first snapshot precedes its panes: keep the saved
        // arrangement for them. Later snapshots prune it after real removals.
        if (!(firstSnapshot && ids.size === 0))
          save(layoutKey(pageId), JSON.stringify(layout));
        replacePage({ ...page, panes, layout });
      },

      commitUserLayout: (rawLayout: ViewportLayout) => {
        const state = store.get();
        if (!isViewportPageReady(state)) return;
        const page = state.pages[state.activePageId!];
        const layout = reconcileLayout(page.pageId, rawLayout, page.panes);
        if (sameViewportLayout(layout, page.layout)) return;
        save(layoutKey(page.pageId), JSON.stringify(layout));
        replacePage({ ...page, layout });
      },

      /** Zoom one pane of the active page to fill its canvas, or restore it
       * with `null`. Ignored until the page is interactive. */
      setZoomedPane: (paneId: string | null) => {
        const state = store.get();
        if (!isViewportPageReady(state)) return;
        const page = state.pages[state.activePageId!];
        if (paneId !== null && !hasViewportPane(page.layout, paneId)) return;
        if ((state.zoomedPanes[page.pageId] ?? null) === paneId) return;
        // A new epoch cancels any gesture in flight: the geometry it started
        // from is no longer on screen.
        store.set({
          zoomedPanes: withZoomedPane(state.zoomedPanes, page.pageId, paneId),
          interactionEpoch: state.interactionEpoch + 1,
        });
      },
    },
  };
}

export type ViewportSession = ReturnType<typeof createViewportState>;

/** Own one viewport session per viewer. */
export function useViewportState(): ViewportSession {
  return React.useState(() => createViewportState())[0];
}
