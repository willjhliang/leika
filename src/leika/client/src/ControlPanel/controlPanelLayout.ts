// Where the control panel sits, remembered per server and workspace. Until
// the viewer moves, resizes or collapses it, it follows the theme's
// `control_layout`; after that the viewer's arrangement wins until a
// double-click on the header resets it.

import React from "react";

import { parseBoundedPersistedJson } from "../persistenceLimits";
import { createStore, type Store } from "../store";
import { browserStorage } from "../utils/persisted";
import { useViewer } from "../ViewerContext";
import type { ThemeConfigurationMessage } from "../WebsocketMessages";
import {
  CONTROL_WIDTH_PX,
  MAX_CONTROL_WIDTH_PX,
  MIN_CONTROL_WIDTH_PX,
} from "./controlWidth";

export type ControlPlacement = ThemeConfigurationMessage["control_layout"];

export interface ControlPanelLayout {
  placement: ControlPlacement;
  /** A floating panel's distance from the canvas's right and top edges. */
  right: number;
  top: number;
  width: number;
  /** Shared by the desktop panel and the phone's bottom sheet. */
  collapsed: boolean;
}

/** The gap a floating panel keeps from the canvas edges it starts against. */
export const FLOATING_INSET_PX = 15;

const STORAGE_KEY_PREFIX = "leika.control-panel:";

export type ControlPanelStorage = Pick<
  Storage,
  "getItem" | "setItem" | "removeItem"
>;

function configuredLayout(placement: ControlPlacement): ControlPanelLayout {
  return {
    placement,
    right: FLOATING_INSET_PX,
    top: FLOATING_INSET_PX,
    width: CONTROL_WIDTH_PX,
    collapsed: false,
  };
}

const isFiniteNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

/** A saved arrangement, or null for none or for anything that is not one. */
export function readControlPanelLayout(
  storage: ControlPanelStorage | null,
  key: string,
): ControlPanelLayout | null {
  let value: unknown;
  try {
    const serialized = storage?.getItem(key);
    if (serialized == null) return null;
    value = parseBoundedPersistedJson(serialized);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const { placement, right, top, width, collapsed } = value as Record<
    string,
    unknown
  >;
  if (
    (placement !== "floating" &&
      placement !== "left" &&
      placement !== "right") ||
    !isFiniteNumber(right) ||
    !isFiniteNumber(top) ||
    !isFiniteNumber(width) ||
    typeof collapsed !== "boolean"
  ) {
    return null;
  }
  return {
    placement,
    right,
    top,
    width: Math.min(
      MAX_CONTROL_WIDTH_PX,
      Math.max(MIN_CONTROL_WIDTH_PX, width),
    ),
    collapsed,
  };
}

export interface ControlPanelSession {
  store: Store<ControlPanelLayout>;
  /** Point the session at the server's workspace (null until the server
   * names it) and the theme's starting placement. */
  sync(
    server: string,
    workspaceId: string | null,
    configured: ControlPlacement,
  ): void;
  /** Show a change without remembering it, mid-gesture. */
  preview(change: Partial<ControlPanelLayout>): void;
  /** Apply a change and remember the arrangement for this workspace. */
  save(change?: Partial<ControlPanelLayout>): void;
  /** Forget the arrangement and follow the theme again. */
  reset(): void;
}

export function createControlPanelSession(
  storage: ControlPanelStorage | null = browserStorage(),
): ControlPanelSession {
  const store = createStore(configuredLayout("left"));
  let key: string | null = null;
  let configured: ControlPlacement = "left";
  let arranged = false;

  // Storage failures leave the panel usable for this session.
  const write = (
    action: (storage: ControlPanelStorage, key: string) => void,
  ) => {
    if (key === null || storage === null) return;
    try {
      action(storage, key);
    } catch {
      // Full or read-only storage.
    }
  };

  return {
    store,
    sync(server, workspaceId, nextConfigured) {
      const nextKey =
        workspaceId === null
          ? null
          : `${STORAGE_KEY_PREFIX}${server}:${workspaceId}`;
      const configuredChanged = nextConfigured !== configured;
      configured = nextConfigured;
      // A reconnect clears the workspace until the server names it again;
      // meanwhile the panel stays put and nothing is saved.
      if (nextKey !== null && nextKey !== key) {
        const saved = readControlPanelLayout(storage, nextKey);
        arranged = saved !== null;
        store.set(saved ?? configuredLayout(configured));
      } else if (configuredChanged && !arranged) {
        store.set(configuredLayout(configured));
      }
      key = nextKey;
    },
    preview: (change) => store.set(change),
    save(change = {}) {
      store.set(change);
      arranged = true;
      write((storage, key) =>
        storage.setItem(key, JSON.stringify(store.get())),
      );
    },
    reset() {
      arranged = false;
      store.set(configuredLayout(configured));
      write((storage, key) => storage.removeItem(key));
    },
  };
}

export const ControlPanelContext =
  React.createContext<ControlPanelSession | null>(null);

/** The viewer's control-panel session, for the app root to provide. */
export function useControlPanelSession(): ControlPanelSession {
  const viewer = useViewer();
  const server = viewer.server;
  const workspaceId = viewer.useGui((state) => state.workspaceId);
  const configured = viewer.useGui((state) => state.theme.control_layout);
  const [session] = React.useState(() => createControlPanelSession());
  React.useLayoutEffect(
    () => session.sync(server, workspaceId, configured),
    [session, server, workspaceId, configured],
  );
  return session;
}

export function useControlPanel(): ControlPanelSession {
  const session = React.useContext(ControlPanelContext);
  if (session === null) {
    throw new Error("useControlPanel must be used within ControlPanelContext");
  }
  return session;
}

/** The desktop panel's width while it is docked at `edge` and collapsed or
 * not as asked, else 0. Expanded, the canvas gives up that width; collapsed,
 * the header keeps that much of the page tabs' row. */
export function useDockedWidth(
  edge: "left" | "right",
  collapsed: boolean,
  mobile: boolean,
): number {
  return useControlPanel().store((layout) =>
    !mobile && layout.placement === edge && layout.collapsed === collapsed
      ? layout.width
      : 0,
  );
}
